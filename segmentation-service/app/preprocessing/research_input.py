"""Bounded, in-memory raster validation before any research backend is acquired."""

import base64
import hashlib
import io
import warnings
from dataclasses import dataclass
from uuid import uuid4

from PIL import Image

from app.core.errors.research import InvalidResearchRequestError
from app.preprocessing.image_loader import ImageLoader
from app.schemas.internal.segmentation import LoadedRasterImage, PreparedSegmentationInput
from app.schemas.requests.research import (
    MAX_RESEARCH_DECODED_BYTES,
    MAX_RESEARCH_ENCODED_BYTES,
    ResearchSegmentationRequest,
)


@dataclass(frozen=True, slots=True)
class ResearchUpload:
    request: PreparedSegmentationInput
    image: LoadedRasterImage
    sha256: str


def prepare_research_upload(request: ResearchSegmentationRequest) -> ResearchUpload:
    try:
        reference = request.image_data_url
        if not reference.isascii() or len(reference) > MAX_RESEARCH_ENCODED_BYTES:
            raise ValueError("Encoded limit")
        header, separator, payload = reference.partition(",")
        formats = {"data:image/png;base64": "PNG", "data:image/jpeg;base64": "JPEG"}
        if not separator or header not in formats or not payload:
            raise ValueError("Invalid data URL")
        if len(payload) > 4 * ((MAX_RESEARCH_DECODED_BYTES + 2) // 3):
            raise ValueError("Decoded limit")
        raw = base64.b64decode(payload, validate=True)
        if not raw or len(raw) > MAX_RESEARCH_DECODED_BYTES:
            raise ValueError("Decoded limit")

        prepared = PreparedSegmentationInput(
            request_id=uuid4().hex,
            hospital_id="",
            patient_id="",
            patient_name="",
            image_type="ULTRASOUND",
            source_type="DATA_URL",
            image_reference=reference,
            mime_type="image/png" if formats[header] == "PNG" else "image/jpeg",
        )
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as image:
                if (image.format != formats[header]
                        or image.width > 4096 or image.height > 4096
                        or image.width * image.height > 16_777_216
                        or image.mode not in {"L", "RGB", "RGBA", "LA", "P"}):
                    raise ValueError("Unsupported raster")
                image.verify()
            # PNG getexif() may load the raster, so inspect it on a fresh decoder
            # after verify(), which Pillow requires immediately after opening.
            with Image.open(io.BytesIO(raw)) as image:
                if getattr(image, "n_frames", 1) != 1 or image.getexif().get(274, 1) != 1:
                    raise ValueError("Unsupported frame count or orientation")
                if ("A" in image.getbands() or "transparency" in image.info) and (
                    image.convert("RGBA").getextrema()[3] != (255, 255)
                ):
                    raise ValueError("Transparent source raster is not supported")
            # The existing loader defines RGB/grayscale conversion and coordinates.
            # Loading here also rejects truncated rasters before model initialization.
            loaded = ImageLoader().load(prepared)
        return ResearchUpload(prepared, loaded, hashlib.sha256(raw).hexdigest())
    except Exception:
        raise InvalidResearchRequestError() from None
