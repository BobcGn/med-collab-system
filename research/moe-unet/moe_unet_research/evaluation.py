"""Offline, non-diagnostic raw/BFS evaluation, separate from frozen training.

Test authorization is a driver-validated selection-record reference, not a
replacement for the driver's provenance checks. Expert outputs are shared-decoder
ablations of jointly trained bottleneck features, NOT independently trained
experts. All geometry is pixel geometry, without clinical interpretation.
"""

from __future__ import annotations

import csv
import json
import re
import time
from contextlib import ExitStack
from numbers import Integral, Real
from pathlib import Path

import numpy as np
import torch
from torch import nn
from torch.utils.data import DataLoader

from . import data, metrics


def _save_json(path: Path, value: dict) -> None:
    serialized = json.dumps(value, indent=2, allow_nan=False) + "\n"
    with path.open("x", encoding="utf-8") as stream:
        stream.write(serialized)


def _check_inputs(split, config, thresholds, strata, authorization) -> list[int]:
    if split not in ("val", "test"):
        raise ValueError("Evaluation supports only val or authorized test, not train")
    # Gate before even constructing a dataset (including when manifest is invalid).
    if split == "test" and (
        not isinstance(authorization, dict)
        or authorization.get("test_started") is not True
        or not isinstance(authorization.get("selection_sha256"), str)
        or re.fullmatch(r"[0-9a-fA-F]{64}", authorization["selection_sha256"]) is None
    ):
        raise ValueError("Test evaluation requires driver-validated authorization")
    if config.get("probability_threshold", 0.5) != 0.5:
        raise ValueError("The frozen probability_threshold must be 0.5")
    if config.get("input_size", 256) != 256 or config.get("batch_size", 2) != 2:
        raise ValueError("Evaluation requires input_size=256 and batch_size=2")
    if (
        not isinstance(thresholds, list)
        or not thresholds
        or any(
            isinstance(value, bool) or not isinstance(value, Integral) or value < 1
            for value in thresholds
        )
    ):
        raise ValueError("thresholds must be a nonempty list of positive integers")
    values = [int(value) for value in thresholds]
    if len(set(values)) != len(values):
        raise ValueError("Duplicate BFS thresholds are not supported")
    if split == "test" and len(values) != 1:
        raise ValueError("Test requires exactly one previously selected BFS threshold")
    if strata is not None:
        keys = ("area_fraction_q25", "area_fraction_q75", "compactness_q75")
        if not isinstance(strata, dict) or any(
            isinstance(strata.get(key), bool)
            or not isinstance(strata.get(key), Real)
            or not np.isfinite(strata[key])
            for key in keys
        ):
            raise ValueError("strata requires three finite predeclared cutoffs")
        if not (0 <= strata[keys[0]] <= strata[keys[1]] <= 1 and strata[keys[2]] >= 0):
            raise ValueError("Invalid area fraction or compactness cutoffs")
    return values


def _probabilities(logits: torch.Tensor, count: int) -> np.ndarray:
    if logits.ndim != 4 or logits.shape[:2] != (count, 1):
        raise ValueError("Expected Nx1xHxW logits")
    if not torch.isfinite(logits).all().item():
        raise FloatingPointError("Non-finite evaluation logits")
    return logits.float().sigmoid().cpu().numpy()[:, 0]


def _diagnostics(weights, features, count: int):
    similarities = rms = None
    if weights is not None:
        weights = weights.float().cpu().numpy()
        if weights.shape != (count, 3):
            raise ValueError("Expected Nx3 router_weights")
        metrics.routing_summary(weights)  # Validate simplex/finite values per batch.
    if features is not None:
        if features.ndim != 5 or features.shape[:2] != (count, 3):
            raise ValueError("Expected Nx3xCxHxW expert_features")
        features = features.float()
        if not torch.isfinite(features).all().item():
            raise FloatingPointError("Non-finite expert features")
        flat = features.flatten(2)
        normalized = torch.nn.functional.normalize(flat, dim=2)
        similarities = torch.bmm(normalized, normalized.transpose(1, 2)).cpu().numpy()
        rms = flat.square().mean(dim=2).sqrt().cpu().numpy()
    rows = []
    for index in range(count):
        row = {}
        for expert in range(3):
            row[f"weight_{expert}"] = (
                float(weights[index, expert]) if weights is not None else None
            )
            row[f"expert_{expert}_feature_rms"] = (
                float(rms[index, expert]) if rms is not None else None
            )
        row["routing_entropy"] = (
            metrics.routing_summary(weights[index : index + 1])["mean_entropy"]
            if weights is not None
            else None
        )
        for a, b in ((0, 1), (0, 2), (1, 2)):
            row[f"expert_cosine_{a}_{b}"] = (
                float(similarities[index, a, b]) if similarities is not None else None
            )
        rows.append(row)
    return rows, weights


def _stratified(rows: list[dict]) -> dict:
    return {
        name: {
            group: metrics.aggregate_metrics(
                row for row in rows if row[f"{name}_group"] == group
            )
            for group in groups
        }
        for name, groups in (
            ("size", ("small", "middle", "large")),
            ("boundary", ("ordinary", "complex")),
        )
    }


def evaluate_one(
    manifest: dict,
    model: nn.Module,
    config: dict,
    split: str,
    output: Path,
    thresholds: list[int],
    strata: dict | None = None,
    authorization: dict | None = None,
) -> dict:
    """Score every split image in manifest order, preserving raw and BFS separately.

    Writes ``raw.csv``, ``bfs_<min>.csv`` and ``summary.json``. Test additionally
    writes ``artifacts/<id>.npz`` for EVERY image, at original mask resolution,
    with probability_raw, target, prediction_raw and prediction_bfs_<min>.
    When available, expert_features are full FP32 bottlenecks and
    expert_probabilities are 3xHxW FP32 shared-decoder ablations. The default
    saves these; save_expert_outputs=False exists for lightweight synthetic tests.
    Validation omits HD95 and NPZs; callers select BFS using val macro Dice only.
    A runtime failure leaves partial CSVs/artifacts plus failure.json and reraises.
    evaluation_wall_seconds includes evaluation IO, never training time.
    """
    thresholds = _check_inputs(split, config, thresholds, strata, authorization)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    start = time.perf_counter()
    modes = [(module, module.training) for module in model.modules()]
    try:
        dataset = data.SegmentationDataset(manifest, split, size=256, augment=False)
        if not len(dataset):
            raise ValueError(f"Cannot evaluate an empty {split} split")
        loader = DataLoader(dataset, batch_size=2, shuffle=False, num_workers=0)
        device = next(model.parameters()).device
        model.eval()
        rows = {"raw": [], **{f"bfs_{value}": [] for value in thresholds}}
        source_rows = {row["id"]: row for row in dataset.rows}
        all_weights = []
        detail_kind = None
        expert_outputs_saved = False
        if split == "test":
            (output / "artifacts").mkdir()
        with ExitStack() as stack, torch.inference_mode():
            streams = {
                name: stack.enter_context(
                    (output / f"{name}.csv").open("x", newline="", encoding="utf-8")
                )
                for name in rows
            }
            writers = {}
            for batch in loader:
                inputs = batch["image"].to(device)
                count = len(batch["id"])
                detail = model.forward_details(inputs)
                probabilities = _probabilities(detail["logits"], count)
                features = detail["expert_features"]
                diagnostics, weights = _diagnostics(
                    detail["router_weights"], features, count
                )
                kind = (weights is not None, features is not None)
                if detail_kind is not None and kind != detail_kind:
                    raise ValueError(
                        "Inconsistent routing/expert availability across batches"
                    )
                detail_kind = kind
                if weights is not None:
                    all_weights.append(weights)
                expert_probabilities = None
                if features is not None:
                    if not callable(getattr(model, "encode", None)) or not callable(
                        getattr(model, "decode", None)
                    ):
                        raise ValueError(
                            "Expert features require model.encode and model.decode"
                        )
                    if split == "test" and config.get("save_expert_outputs", True):
                        # No expert retraining: the same eval-mode decoder and skips
                        # are applied independently to each original bottleneck.
                        _, skips = model.encode(inputs)
                        expert_probabilities = [
                            _probabilities(
                                model.decode(features[:, expert], skips), count
                            )
                            for expert in range(3)
                        ]
                        expert_outputs_saved = True
                for index, identifier in enumerate(batch["id"]):
                    _, target = dataset.original_pair(identifier)
                    probability = data.restore_probability(
                        probabilities[index], *target.shape
                    ).astype(np.float32, copy=False)
                    raw = (probability >= 0.5).astype(np.uint8)
                    predictions = {
                        "raw": raw,
                        **{
                            f"bfs_{value}": raw.copy()
                            if value == 1
                            else metrics.remove_small_components(raw, value)
                            for value in thresholds
                        },
                    }
                    morphology = metrics.morphology_features(target)
                    area_fraction = morphology["area_px"] / target.size
                    common = {
                        "id": identifier,
                        "case": source_rows[identifier]["case"],
                        **morphology,
                        "gt_area_fraction": area_fraction,
                        **diagnostics[index],
                    }
                    if strata is not None:
                        common["size_group"] = (
                            "small"
                            if area_fraction <= strata["area_fraction_q25"]
                            else "large"
                            if area_fraction > strata["area_fraction_q75"]
                            else "middle"
                        )
                        common["boundary_group"] = (
                            "complex"
                            if morphology["compactness"] is not None
                            and morphology["compactness"] >= strata["compactness_q75"]
                            else "ordinary"
                        )
                    for name, prediction in predictions.items():
                        score = metrics.binary_metrics(prediction, target)
                        row = {
                            **common,
                            **score,
                            "prediction_empty_failure": score["target_pixels"] > 0
                            and score["predicted_pixels"] == 0,
                            "zero_overlap": score["target_pixels"] > 0
                            and score["tp"] == 0,
                        }
                        if split == "test":
                            row.update(metrics.hd95(prediction, target))
                        if name not in writers:
                            writers[name] = csv.DictWriter(
                                streams[name], fieldnames=list(row)
                            )
                            writers[name].writeheader()
                        writers[name].writerow(row)
                        streams[name].flush()
                        rows[name].append(row)
                    if split == "test":
                        artifact = {
                            "probability_raw": probability,
                            "target": target.astype(np.uint8, copy=False),
                            **{
                                f"prediction_{name}": prediction
                                for name, prediction in predictions.items()
                            },
                        }
                        if expert_probabilities is not None:
                            artifact["expert_features"] = (
                                features[index].float().cpu().numpy()
                            )
                            artifact["expert_probabilities"] = np.stack(
                                [
                                    data.restore_probability(
                                        values[index], *target.shape
                                    )
                                    for values in expert_probabilities
                                ]
                            ).astype(np.float32, copy=False)
                        with (output / "artifacts" / f"{identifier}.npz").open(
                            "xb"
                        ) as f:
                            np.savez_compressed(f, **artifact)
        summary = {
            "split": split,
            "variants": {
                name: metrics.aggregate_metrics(values) for name, values in rows.items()
            },
            "stratified": {name: _stratified(values) for name, values in rows.items()}
            if strata is not None
            else {},
            "routing": metrics.routing_summary(np.concatenate(all_weights))
            if all_weights
            else None,
            "image_count": len(dataset),
            "output": str(output),
            "evaluation_wall_seconds": time.perf_counter() - start,
            "expert_output_interpretation": (
                "Shared-decoder ablations of jointly trained expert bottlenecks; "
                "not independently trained experts or clinical semantic assignments."
            )
            if expert_outputs_saved
            else None,
        }
        _save_json(output / "summary.json", summary)
        return summary
    except Exception as error:
        _save_json(
            output / "failure.json",
            {
                "split": split,
                "exception_type": type(error).__name__,
                "message": str(error),
                "evaluation_wall_seconds": time.perf_counter() - start,
            },
        )
        raise
    finally:
        for module, training in modes:
            module.training = training
