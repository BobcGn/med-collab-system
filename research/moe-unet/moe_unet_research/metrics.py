"""Isolated image-macro binary metrics; pixel geometry is not clinical measurement."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable, Mapping
from math import pi
from numbers import Integral
from typing import Any

import numpy as np

__all__ = [
    "binary_metrics",
    "aggregate_metrics",
    "hd95",
    "remove_small_components",
    "morphology_features",
    "routing_summary",
]


def _binary_mask(value: np.ndarray) -> np.ndarray:
    mask = np.asarray(value)
    if mask.ndim != 2 or mask.size == 0:
        raise ValueError("A binary mask must be a nonempty HW array")
    if not np.isin(mask, (0, 1)).all():
        raise ValueError("Binary masks must contain only 0 and 1, not probabilities")
    return mask.astype(bool, copy=False)


def _mask_pair(
    prediction: np.ndarray, target: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    predicted, truth = _binary_mask(prediction), _binary_mask(target)
    if predicted.shape != truth.shape:
        raise ValueError(f"Mask shapes differ: {predicted.shape} versus {truth.shape}")
    return predicted, truth


def binary_metrics(prediction: np.ndarray, target: np.ndarray) -> dict[str, Any]:
    """Double-empty Dice/IoU=1, single-empty=0; undefined P/R=1 only double-empty.

    Does not compute HD95 (and does not require SciPy). Merge ``hd95(...)`` into
    the returned row when boundary-distance evaluation is wanted.
    """
    predicted, truth = _mask_pair(prediction, target)
    tp = int(np.count_nonzero(predicted & truth))
    fp = int(np.count_nonzero(predicted & ~truth))
    fn = int(np.count_nonzero(~predicted & truth))
    tn = int(np.count_nonzero(~predicted & ~truth))
    predicted_pixels, target_pixels = tp + fp, tp + fn
    double_empty = predicted_pixels == target_pixels == 0
    return {
        "dice": 2.0 * tp / (predicted_pixels + target_pixels)
        if not double_empty
        else 1.0,
        "iou": tp / (tp + fp + fn) if not double_empty else 1.0,
        "precision": tp / predicted_pixels if predicted_pixels else float(double_empty),
        "recall": tp / target_pixels if target_pixels else float(double_empty),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "target_pixels": target_pixels,
        "predicted_pixels": predicted_pixels,
        "image_pixels": int(truth.size),
    }


def hd95(prediction: np.ndarray, target: np.ndarray) -> dict[str, Any]:
    """95th percentile of pooled bidirectional nearest-surface distances, in pixels.

    A surface pixel has at least one background four-neighbor; image exterior
    counts as background (cross-shaped erosion, border_value=0). Distances are
    Euclidean between pixel centers with unit spacing, not physical mm. Uses
    NumPy's linear percentile interpolation. Both empty returns 0; one empty
    returns null, never a misleading finite distance. SciPy is imported only
    here; calling this function requires SciPy, even for empty masks.
    """
    predicted, truth = _mask_pair(prediction, target)
    from scipy.ndimage import binary_erosion, distance_transform_edt

    if not predicted.any() and not truth.any():
        return {"hd95_px": 0.0, "hd95_status": "both_empty"}
    if not predicted.any() or not truth.any():
        return {"hd95_px": None, "hd95_status": "one_empty"}
    cross = np.array([[0, 1, 0], [1, 1, 1], [0, 1, 0]], dtype=bool)
    predicted_surface = predicted & ~binary_erosion(
        predicted, structure=cross, border_value=0
    )
    truth_surface = truth & ~binary_erosion(truth, structure=cross, border_value=0)
    distances = np.concatenate(
        (
            distance_transform_edt(~truth_surface)[predicted_surface],
            distance_transform_edt(~predicted_surface)[truth_surface],
        )
    )
    return {"hd95_px": float(np.percentile(distances, 95)), "hd95_status": "finite"}


def aggregate_metrics(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Preserve baseline macro/cohort fields and explicitly account for failures.

    ``macro_hd95_px`` averages numeric HD95 values, including both-empty zeros;
    ``hd95_finite_count`` is its denominator. One-empty failures are counted, not
    assigned a distance or silently dropped. Rows without HD95 are counted as
    missing. Neither omission changes Dice/P/R/IoU or their cohort membership.
    Failure counters for empty predictions and zero overlap refer to positive GT
    only; zero overlap includes empty predictions. All empty means are null.
    """
    samples = list(rows)

    def macro(cohort: list[Mapping[str, Any]]) -> dict[str, Any]:
        return {
            "image_count": len(cohort),
            **{
                f"macro_{name}": float(np.mean([row[name] for row in cohort]))
                if cohort
                else None
                for name in ("dice", "iou", "precision", "recall")
            },
        }

    positives = [row for row in samples if row["target_pixels"] > 0]
    empty = [row for row in samples if row["target_pixels"] == 0]
    false_positives = sum(row["predicted_pixels"] > 0 for row in empty)
    distances: list[float] = []
    one_empty = both_empty = missing = 0
    for row in samples:
        if "hd95_status" not in row and "hd95_px" not in row:
            missing += 1
            continue
        if "hd95_status" not in row or "hd95_px" not in row:
            raise ValueError("HD95 rows require both hd95_px and hd95_status")
        status, value = row["hd95_status"], row["hd95_px"]
        if status == "one_empty":
            if value is not None:
                raise ValueError("one_empty HD95 must be null")
            one_empty += 1
        elif status in ("finite", "both_empty"):
            if value is None or not np.isfinite(value) or value < 0:
                raise ValueError("Finite HD95 must be a nonnegative finite distance")
            if status == "both_empty":
                if value != 0:
                    raise ValueError("both_empty HD95 must be zero")
                both_empty += 1
            distances.append(float(value))
        else:
            raise ValueError("HD95 rows require hd95_px and a valid hd95_status")
    return {
        **macro(samples),
        "positive_cohort": macro(positives),
        "empty_gt_count": len(empty),
        "empty_gt_false_positive_count": false_positives,
        "empty_gt_false_positive_rate": false_positives / len(empty) if empty else None,
        "empty_gt_mean_foreground_fraction": (
            float(
                np.mean(
                    [row["predicted_pixels"] / row["image_pixels"] for row in empty]
                )
            )
            if empty
            else None
        ),
        "macro_hd95_px": float(np.mean(distances)) if distances else None,
        "hd95_finite_count": len(distances),
        "one_empty_count": one_empty,
        "both_empty_count": both_empty,
        "hd95_missing_count": missing,
        "prediction_empty_failure_count": sum(
            row["predicted_pixels"] == 0 for row in positives
        ),
        "zero_overlap_count": sum(row["tp"] == 0 for row in positives),
    }


def remove_small_components(mask: np.ndarray, min_size: int) -> np.ndarray:
    """Keep four-connected BFS components of at least min_size original pixels.

    Returns a fresh uint8 binary HW array; diagonal contact is not connectivity.
    """
    foreground = _binary_mask(mask)
    if isinstance(min_size, bool) or not isinstance(min_size, Integral) or min_size < 1:
        raise ValueError("min_size must be a positive integer")
    visited = np.zeros(foreground.shape, dtype=bool)
    cleaned = np.zeros(foreground.shape, dtype=np.uint8)
    height, width = foreground.shape
    for start_y, start_x in np.argwhere(foreground):
        if visited[start_y, start_x]:
            continue
        start = (int(start_y), int(start_x))
        queue = deque([start])
        visited[start] = True
        component = []
        while queue:
            y, x = queue.popleft()
            component.append((y, x))
            for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                ny, nx = y + dy, x + dx
                if 0 <= ny < height and 0 <= nx < width:
                    if foreground[ny, nx] and not visited[ny, nx]:
                        visited[ny, nx] = True
                        queue.append((ny, nx))
        if len(component) >= min_size:
            ys, xs = zip(*component, strict=True)
            cleaned[ys, xs] = 1
    return cleaned


def morphology_features(mask: np.ndarray) -> dict[str, Any]:
    """Area and exposed-four-edge perimeter, inclusive bbox width/height ratio.

    Empty masks have zero area/perimeter and null aspect/compactness. Compactness
    is p²/(4πA); no physical spacing or semantic interpretation is assumed.
    """
    foreground = _binary_mask(mask)
    area = int(foreground.sum())
    padded = np.pad(foreground.astype(np.int8), 1)
    perimeter = int(
        np.abs(np.diff(padded, axis=0)).sum() + np.abs(np.diff(padded, axis=1)).sum()
    )
    ys, xs = np.nonzero(foreground)
    return {
        "area_px": area,
        "perimeter_px": perimeter,
        "bbox_aspect_ratio": float(
            (xs.max() - xs.min() + 1) / (ys.max() - ys.min() + 1)
        )
        if area
        else None,
        "compactness": perimeter**2 / (4 * pi * area) if area else None,
    }


def routing_summary(weights: np.ndarray) -> dict[str, Any]:
    """Summarize nonempty Nx3 simplex weights (natural-log entropy, population std).

    Argmax usage is an image fraction; ties pick the first expert deterministically.
    Uniform fixed averaging thus reports usage [1,0,0], NOT collapse. The warning
    uses max(mean_weights)>0.9, not argmax usage or mean per-image confidence.
    """
    values = np.asarray(weights, dtype=np.float64)
    if values.ndim != 2 or values.shape[1] != 3 or values.shape[0] == 0:
        raise ValueError("Routing weights must have nonempty Nx3 shape")
    if not np.isfinite(values).all() or (values < 0).any() or (values > 1).any():
        raise ValueError("Routing weights must be finite probabilities")
    if not np.allclose(values.sum(axis=1), 1.0, rtol=0, atol=1e-6):
        raise ValueError("Routing weights must sum to one per image")
    log_values = np.zeros_like(values)
    np.log(values, out=log_values, where=values > 0)
    entropy = float(-(values * log_values).sum(axis=1).mean())
    mean = values.mean(axis=0)
    return {
        "mean_weights": mean.tolist(),
        "mean_entropy": entropy,
        "normalized_entropy": entropy / float(np.log(3)),
        "argmax_usage": (
            np.bincount(values.argmax(axis=1), minlength=3) / len(values)
        ).tolist(),
        "weight_std": values.std(axis=0).tolist(),
        "collapse_warning": bool(mean.max() > 0.9),
    }
