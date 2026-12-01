import base64
import io

import numpy as np
import pytest
from PIL import Image

from app.core.errors.research import InvalidResearchRequestError
from app.preprocessing.research_input import prepare_research_upload
from app.schemas.requests.research import ResearchSegmentationRequest


def request(image):
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return ResearchSegmentationRequest(image_data_url="data:image/png;base64," + base64.b64encode(
        buffer.getvalue()
    ).decode("ascii"))


@pytest.mark.parametrize("image", [
    Image.new("L", (4097, 1)),
    Image.fromarray(np.zeros((8, 8), dtype=np.uint16)),
    Image.new("RGBA", (8, 8), (255, 0, 0, 0)),
])
def test_unsupported_geometry_bit_depth_and_transparency_reject_before_backend(image):
    with pytest.raises(InvalidResearchRequestError):
        prepare_research_upload(request(image))


def test_opaque_8bit_rgba_keeps_the_same_unrotated_source_pixels():
    upload = prepare_research_upload(request(Image.new("RGBA", (13, 7), (64, 64, 64, 255))))
    assert upload.image.preview_rgb.shape == (7, 13, 3)
    np.testing.assert_array_equal(upload.image.preview_rgb, np.full((7, 13, 3), 64, dtype=np.uint8))
