"""Synthetic regression only: no data, model runs, or production imports."""

import builtins
import math
import subprocess
import sys

import numpy as np
import pytest
from moe_unet_research.metrics import (
    aggregate_metrics,
    binary_metrics,
    hd95,
    morphology_features,
    remove_small_components,
    routing_summary,
)


@pytest.mark.parametrize(
    "prediction,target,expected",
    [
        ([[0, 0]], [[0, 0]], (1, 1, 1, 1)),
        ([[0, 0]], [[1, 0]], (0, 0, 0, 0)),
        ([[1, 0]], [[0, 0]], (0, 0, 0, 0)),
        ([[1, 0]], [[1, 0]], (1, 1, 1, 1)),
        ([[1, 0]], [[0, 1]], (0, 0, 0, 0)),
        ([[1, 1, 0, 0]], [[1, 0, 1, 0]], (0.5, 1 / 3, 0.5, 0.5)),
    ],
)
def test_binary_conventions(prediction, target, expected):
    row = binary_metrics(np.array(prediction), np.array(target))
    assert [
        row[key] for key in ("dice", "iou", "precision", "recall")
    ] == pytest.approx(expected)
    assert row["tp"] + row["fp"] + row["fn"] + row["tn"] == row["image_pixels"]
    assert row["target_pixels"] == row["tp"] + row["fn"]
    assert row["predicted_pixels"] == row["tp"] + row["fp"]


@pytest.mark.parametrize(
    "invalid", [[], [0, 1], np.zeros((1, 1, 1)), [[0.5]], [[2]], [[np.nan]]]
)
def test_invalid_masks(invalid):
    for operation in (
        lambda: binary_metrics(invalid, [[0]]),
        lambda: remove_small_components(invalid, 1),
        lambda: morphology_features(invalid),
        lambda: hd95(invalid, [[0]]),
    ):
        with pytest.raises(ValueError):
            operation()


def test_shape_mismatch():
    for function in (binary_metrics, hd95):
        with pytest.raises(ValueError, match="shapes differ"):
            function(np.zeros((2, 2)), np.zeros((1, 4)))


def test_macro_not_pixel_pooled_and_positive_failures():
    rows = [
        binary_metrics([[1]], [[1]]),
        binary_metrics(np.zeros((10, 10)), np.ones((10, 10))),
        binary_metrics([[1, 0]], [[0, 1]]),
        binary_metrics([[0, 0]], [[0, 0]]),
        binary_metrics([[1, 0]], [[0, 0]]),
    ]
    result = aggregate_metrics(iter(rows))
    assert result["image_count"] == 5
    assert result["macro_dice"] == pytest.approx(2 / 5)
    assert result["positive_cohort"]["macro_dice"] == pytest.approx(1 / 3)
    assert result["positive_cohort"]["image_count"] == 3
    assert result["empty_gt_count"] == 2
    assert result["empty_gt_false_positive_count"] == 1
    assert result["empty_gt_false_positive_rate"] == 0.5
    assert result["empty_gt_mean_foreground_fraction"] == 0.25
    assert result["prediction_empty_failure_count"] == 1
    assert result["zero_overlap_count"] == 2
    assert result["hd95_missing_count"] == 5
    assert result["macro_hd95_px"] is None


def test_empty_cohorts_are_null():
    result = aggregate_metrics([])
    assert result["image_count"] == result["positive_cohort"]["image_count"] == 0
    for key in (
        "macro_dice",
        "macro_iou",
        "macro_precision",
        "macro_recall",
        "macro_hd95_px",
        "empty_gt_false_positive_rate",
        "empty_gt_mean_foreground_fraction",
    ):
        assert result[key] is None
    assert result["positive_cohort"]["macro_dice"] is None
    assert (
        result["hd95_finite_count"]
        == result["one_empty_count"]
        == result["both_empty_count"]
        == 0
    )
    assert (
        aggregate_metrics([binary_metrics([[1]], [[1]])])[
            "empty_gt_false_positive_rate"
        ]
        is None
    )
    assert (
        aggregate_metrics([binary_metrics([[0]], [[0]])])["positive_cohort"][
            "macro_dice"
        ]
        is None
    )


def test_hd95_aggregation_explicit_failures_without_scipy():
    rows = [
        {**binary_metrics([[1]], [[1]]), "hd95_px": 4.0, "hd95_status": "finite"},
        {**binary_metrics([[0]], [[0]]), "hd95_px": 0.0, "hd95_status": "both_empty"},
        {**binary_metrics([[0]], [[1]]), "hd95_px": None, "hd95_status": "one_empty"},
        {**binary_metrics([[1]], [[0]]), "hd95_px": None, "hd95_status": "one_empty"},
    ]
    result = aggregate_metrics(rows)
    assert result["macro_hd95_px"] == 2.0
    assert result["hd95_finite_count"] == 2
    assert result["one_empty_count"] == 2
    assert result["both_empty_count"] == 1
    assert result["hd95_missing_count"] == 0
    assert result["macro_dice"] == 0.5  # Failures stay in the Dice denominator.
    failures = aggregate_metrics(rows[2:])
    assert failures["macro_hd95_px"] is None
    assert failures["one_empty_count"] == 2
    assert failures["hd95_finite_count"] == 0


@pytest.mark.parametrize(
    "fields",
    [
        {"hd95_px": 1},
        {"hd95_status": "one_empty"},
        {"hd95_px": 1, "hd95_status": "unknown"},
        {"hd95_px": 1, "hd95_status": "one_empty"},
        {"hd95_px": 1, "hd95_status": "both_empty"},
        {"hd95_px": None, "hd95_status": "finite"},
        {"hd95_px": np.inf, "hd95_status": "finite"},
        {"hd95_px": -1, "hd95_status": "finite"},
    ],
)
def test_invalid_hd95_rows_not_silently_dropped(fields):
    with pytest.raises(ValueError):
        aggregate_metrics([{**binary_metrics([[1]], [[1]]), **fields}])


def test_scipy_lazy_and_missing_dependency(monkeypatch):
    # A fresh process checks import time, regardless of other tests importing SciPy.
    subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys; import moe_unet_research.metrics; "
                "assert not any(k == 'scipy' or k.startswith('scipy.') for k in sys.modules); "
                "assert 'torch' not in sys.modules; assert 'app' not in sys.modules"
            ),
        ],
        check=True,
    )
    original_import = builtins.__import__

    def without_scipy(name, *args, **kwargs):
        if name == "scipy" or name.startswith("scipy."):
            raise ModuleNotFoundError("SciPy deliberately unavailable")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", without_scipy)
    assert binary_metrics([[0]], [[0]])["dice"] == 1
    assert aggregate_metrics([binary_metrics([[1]], [[1]])])["macro_dice"] == 1
    with pytest.raises(ModuleNotFoundError, match="deliberately unavailable"):
        hd95([[0]], [[0]])


@pytest.mark.parametrize("dx,dy,distance", [(0, 0, 0), (3, 0, 3), (3, 4, 5)])
def test_hd95_single_pixel_translation(dx, dy, distance):
    pytest.importorskip("scipy.ndimage", reason="HD95 requires optional SciPy")
    predicted, target = np.zeros((12, 12)), np.zeros((12, 12))
    predicted[2, 2] = target[2 + dy, 2 + dx] = 1
    assert hd95(predicted, target) == {
        "hd95_px": float(distance),
        "hd95_status": "finite",
    }
    assert hd95(target, predicted) == hd95(predicted, target)


def test_hd95_empty_cases():
    pytest.importorskip("scipy.ndimage", reason="HD95 requires optional SciPy")
    assert hd95([[0]], [[0]]) == {"hd95_px": 0.0, "hd95_status": "both_empty"}
    assert hd95([[0]], [[1]]) == {"hd95_px": None, "hd95_status": "one_empty"}
    assert hd95([[1]], [[0]]) == {"hd95_px": None, "hd95_status": "one_empty"}


def test_hd95_pooled_percentile_and_four_connected_surface():
    pytest.importorskip("scipy.ndimage", reason="HD95 requires optional SciPy")
    # The central pixel has four foreground neighbors, so is NOT surface.
    predicted = np.array([[0, 1, 0], [1, 1, 1], [0, 1, 0]])
    target = np.array([[0, 1, 0], [0, 0, 0], [0, 0, 0]])
    expected = np.percentile([0, math.sqrt(2), math.sqrt(2), 2, 0], 95)
    assert hd95(predicted, target)["hd95_px"] == pytest.approx(expected)
    # Unequal surface sizes distinguish pooled percentile from max of directed p95.
    predicted = np.zeros((3, 11), dtype=bool)
    predicted[1, :11] = True
    target = np.zeros_like(predicted)
    target[1, 0] = True
    assert hd95(predicted, target)["hd95_px"] == pytest.approx(
        np.percentile([*range(11), 0], 95)
    )
    assert hd95(np.ones((3, 3)), np.ones((3, 3)))["hd95_px"] == 0


def test_bfs_diagonal_threshold_border_and_no_mutation():
    mask = np.array([[1, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]], dtype=np.uint8)
    original = mask.copy()
    cleaned = remove_small_components(mask, 2)
    np.testing.assert_array_equal(cleaned, [[1, 1, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0]])
    np.testing.assert_array_equal(mask, original)
    assert cleaned.dtype == np.uint8 and cleaned.shape == mask.shape
    np.testing.assert_array_equal(remove_small_components(mask, np.int64(1)), mask)
    assert not remove_small_components(mask, 3).any()
    assert not remove_small_components(np.zeros((2, 3)), 1).any()


@pytest.mark.parametrize("min_size", [0, -1, 1.5, True, "2", None])
def test_bfs_invalid_min_size(min_size):
    with pytest.raises(ValueError):
        remove_small_components([[1]], min_size)


def test_morphology_rectangle_and_empty():
    rectangle = np.zeros((5, 8))
    rectangle[1:3, 2:6] = 1
    result = morphology_features(rectangle)
    assert result == {
        "area_px": 8,
        "perimeter_px": 12,
        "bbox_aspect_ratio": 2,
        "compactness": 144 / (32 * math.pi),
    }
    assert morphology_features(np.zeros((2, 3))) == {
        "area_px": 0,
        "perimeter_px": 0,
        "bbox_aspect_ratio": None,
        "compactness": None,
    }
    assert morphology_features(np.ones((2, 4)))["perimeter_px"] == 12
    assert morphology_features(np.eye(2))["perimeter_px"] == 8


def test_routing_uniform_and_collapse():
    uniform = routing_summary(np.full((4, 3), 1 / 3))
    assert uniform["mean_entropy"] == pytest.approx(math.log(3))
    assert uniform["normalized_entropy"] == pytest.approx(1)
    assert uniform["mean_weights"] == pytest.approx([1 / 3] * 3)
    assert uniform["weight_std"] == [0, 0, 0]
    assert uniform["argmax_usage"] == [1, 0, 0]  # First-index ties, not collapse.
    assert not uniform["collapse_warning"]
    collapsed = routing_summary(np.array([[0, 1, 0], [0, 1, 0]]))
    assert collapsed["collapse_warning"]
    assert collapsed["mean_entropy"] == collapsed["normalized_entropy"] == 0
    assert collapsed["argmax_usage"] == [0, 1, 0]
    balanced = routing_summary(np.eye(3))
    assert not balanced["collapse_warning"]
    assert balanced["weight_std"] == pytest.approx([math.sqrt(2 / 9)] * 3)


@pytest.mark.parametrize(
    "weights",
    [
        [],
        [[0.5, 0.5]],
        np.zeros((0, 3)),
        [[1, 1, 1]],
        [[-0.1, 0.1, 1]],
        [[np.nan, 0, 1]],
        [[np.inf, 0, 0]],
    ],
)
def test_invalid_routing(weights):
    with pytest.raises(ValueError):
        routing_summary(weights)
