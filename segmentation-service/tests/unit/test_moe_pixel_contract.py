from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pytest

from app.postprocessing.mask_ops import remove_small_components
from app.preprocessing.transforms import prepare_tensor, restore_probabilities


def test_four_connected_cleanup_keeps_64_and_65_but_not_63_or_diagonals():
    mask = np.zeros((7, 80), dtype=np.uint8)
    mask[0, :63] = 1
    mask[3, :64] = 1
    mask[6, :65] = 1
    cleaned = remove_small_components(mask, 64)
    assert cleaned.sum() == 129
    assert cleaned[0].sum() == 0
    assert cleaned[3].sum() == 64
    assert cleaned[6].sum() == 65
    diagonal = np.zeros((8, 16), dtype=np.uint8)
    diagonal[:4, :8] = 1
    diagonal[4:, 8:] = 1
    assert remove_small_components(diagonal, 64).sum() == 0


def test_threshold_is_inclusive_and_restoration_keeps_float32():
    below = np.nextafter(np.float32(0.5), np.float32(0))
    above = np.nextafter(np.float32(0.5), np.float32(1))
    values = np.array([[below, 0.5, above]], dtype=np.float32)
    restored = restore_probabilities(values, 1, 3)
    assert restored.dtype == np.float32
    np.testing.assert_array_equal(restored >= 0.5, [[False, True, True]])


def test_non_square_transform_matches_frozen_research_reference_without_a_model():
    pytest.importorskip("torch")
    path = Path(__file__).resolve().parents[3] / "research/moe-unet/moe_unet_research/data.py"
    spec = importlib.util.spec_from_file_location("research_transform_reference", path)
    reference = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reference)
    ramp = np.arange(256 * 256, dtype=np.float32).reshape(256, 256) / 65535
    np.testing.assert_array_equal(
        restore_probabilities(ramp, 197, 311), reference.restore_probability(ramp, 197, 311)
    )
    image = ramp[:197, :211]
    np.testing.assert_array_equal(
        prepare_tensor(image, 256, 256), reference.preprocess_image(image)
    )
