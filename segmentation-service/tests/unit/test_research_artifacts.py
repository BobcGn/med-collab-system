"""Synthetic raster fixtures only; no files, checkpoints, or research data are read."""

import base64
import hashlib
import io

import numpy as np
import pytest
from PIL import Image

from app.services.storage.research_artifacts import (
    OVERLAY_ALPHA,
    canonical_mask_sha256,
    encode_research_artifacts,
)


def decode_png(artifact):
    raw = base64.b64decode(artifact.base64, validate=True)
    assert raw.startswith(b"\x89PNG\r\n\x1a\n")
    assert artifact.mime_type == "image/png"
    assert hashlib.sha256(raw).hexdigest() == artifact.sha256
    with Image.open(io.BytesIO(raw)) as image:
        assert image.format == "PNG"
        assert not image.info  # No paths, EXIF, timestamps, or other upload metadata.
        return np.asarray(image).copy(), image.mode


@pytest.mark.parametrize("empty", [False, True])
def test_deterministic_original_geometry_binary_png_canonical_sha_and_red_overlay(empty):
    height, width = 11, 23
    y, x = np.indices((height, width))
    original = np.stack((x * 9, y * 20, (x + y) * 5), axis=-1).astype(np.uint8)
    mask = np.zeros((height, width), dtype=np.uint8)
    if not empty:
        mask[:3, :7] = 1  # Asymmetric, includes the top-left boundary.
        mask[7:, -2:] = 1
        mask[9, 4] = 1
    original_before, mask_before = original.copy(), mask.copy()

    artifacts = encode_research_artifacts(original, mask)
    assert artifacts == encode_research_artifacts(original, mask)
    saved_mask, mode = decode_png(artifacts.mask)
    assert mode == "L"
    assert saved_mask.shape == (height, width)
    assert set(np.unique(saved_mask)).issubset({0, 255})
    np.testing.assert_array_equal(saved_mask, mask * 255)
    np.testing.assert_array_equal(saved_mask.astype(bool), mask.astype(bool))
    canonical = hashlib.sha256(b"mask-u8-v1:11:23:" + mask.tobytes(order="C")).hexdigest()
    assert artifacts.mask.raster_sha256 == canonical
    assert artifacts.mask.sha256 != canonical

    overlay, mode = decode_png(artifacts.overlay)
    assert mode == "RGB"
    assert overlay.shape == original.shape
    foreground = mask.astype(bool)
    expected = original.copy()
    expected[foreground] = (
        (
            original[foreground].astype(np.uint32) * (255 - OVERLAY_ALPHA)
            + np.array([255, 0, 0], dtype=np.uint32) * OVERLAY_ALPHA
            + 127
        )
        // 255
    ).astype(np.uint8)
    np.testing.assert_array_equal(overlay, expected)
    np.testing.assert_array_equal(overlay[~foreground], original[~foreground])
    np.testing.assert_array_equal(original, original_before)
    np.testing.assert_array_equal(mask, mask_before)


def test_canonical_hash_is_c_order_uint8_with_height_then_width_not_png_bytes():
    mask = np.zeros((7, 13), dtype=np.uint8)
    mask[1:5, 2:7] = 1
    noncontiguous = mask[:, ::-1]
    assert not noncontiguous.flags.c_contiguous
    expected = hashlib.sha256(
        b"mask-u8-v1:7:13:" + np.ascontiguousarray(noncontiguous).tobytes()
    ).hexdigest()
    assert canonical_mask_sha256(noncontiguous) == expected
    assert canonical_mask_sha256(mask) != canonical_mask_sha256(mask.T)
    assert canonical_mask_sha256(mask) != canonical_mask_sha256(mask.reshape(1, -1))


@pytest.mark.parametrize(
    "mask",
    [
        None,
        np.zeros((0, 3), dtype=np.uint8),
        np.zeros((2, 3, 1), dtype=np.uint8),
        np.zeros((2, 3), dtype=np.float32),
        np.full((2, 3), 255, dtype=np.uint8),
        np.full((2, 3), 2, dtype=np.uint8),
    ],
)
def test_missing_or_nonbinary_mask_is_not_a_valid_empty_artifact(mask):
    with pytest.raises(ValueError):
        canonical_mask_sha256(mask)


@pytest.mark.parametrize(
    "preview",
    [
        np.zeros((7, 12, 3), dtype=np.uint8),
        np.zeros((7, 13, 3), dtype=np.float32),
        np.zeros((7, 13, 4), dtype=np.uint8),
    ],
)
def test_overlay_refuses_geometry_or_dtype_repair(preview):
    with pytest.raises(ValueError):
        encode_research_artifacts(preview, np.zeros((7, 13), dtype=np.uint8))
