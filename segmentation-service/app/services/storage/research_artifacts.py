"""Deterministic research PNGs. All buffers remain in memory, including empty masks."""

import base64
import hashlib
import io

import numpy as np
from PIL import Image

from app.schemas.responses.research import ResearchArtifacts, ResearchMaskPng, ResearchPng

OVERLAY_ALPHA = 115


def canonical_mask_sha256(binary_mask: np.ndarray) -> str:
    if (
        not isinstance(binary_mask, np.ndarray)
        or binary_mask.dtype != np.uint8
        or binary_mask.ndim != 2
        or not binary_mask.size
        or not np.isin(binary_mask, (0, 1)).all()
    ):
        raise ValueError("Expected a nonempty HW uint8 0/1 mask")
    height, width = binary_mask.shape
    prefix = f"mask-u8-v1:{height}:{width}:".encode("ascii")
    return hashlib.sha256(prefix + binary_mask.tobytes(order="C")).hexdigest()


def _png(image: Image.Image) -> ResearchPng:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=False, compress_level=9)
    raw = buffer.getvalue()
    return ResearchPng(
        base64=base64.b64encode(raw).decode("ascii"),
        sha256=hashlib.sha256(raw).hexdigest(),
    )


def encode_research_artifacts(
    preview_rgb: np.ndarray, binary_mask: np.ndarray
) -> ResearchArtifacts:
    raster_sha256 = canonical_mask_sha256(binary_mask)
    if preview_rgb.dtype != np.uint8 or preview_rgb.shape != (*binary_mask.shape, 3):
        raise ValueError("Original RGB geometry does not match the mask")
    mask = _png(Image.fromarray(binary_mask * np.uint8(255)))

    # Only actual BFS foreground receives red alpha, in original loader coordinates.
    # No contour reconstruction, smoothing, bounding-box fill, or EXIF rotation.
    red_layer = np.zeros((*binary_mask.shape, 4), dtype=np.uint8)
    red_layer[binary_mask.astype(bool)] = (255, 0, 0, OVERLAY_ALPHA)
    overlay = Image.alpha_composite(
        Image.fromarray(preview_rgb).convert("RGBA"), Image.fromarray(red_layer)
    ).convert("RGB")
    return ResearchArtifacts(
        mask=ResearchMaskPng(**mask.model_dump(), raster_sha256=raster_sha256),
        overlay=_png(overlay),
    )
