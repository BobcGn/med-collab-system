"""Descriptive reporting of the complete frozen E0--E3 evaluation grid.

This module only consumes summaries; it never loads models, selects a run, or
scores images. ``runs`` retains the complete input records (including failures).
All cross-seed statistics are unweighted statistics of seed-level macro means,
not pooled image statistics. A null is never replaced with zero.
"""

from __future__ import annotations

import copy
import csv
import io
import json
import math
from pathlib import Path
from statistics import mean, stdev

__all__ = ["summarize_evaluations"]

_EXPERIMENTS = ("E0", "E1", "E2", "E3")
_SEEDS = (42, 43, 44)
_METRICS = ("dice", "iou", "precision", "recall", "hd95_px")
_COUNTS = (
    "image_count",
    "empty_gt_count",
    "empty_gt_false_positive_count",
    "hd95_finite_count",
    "one_empty_count",
    "both_empty_count",
    "hd95_missing_count",
    "prediction_empty_failure_count",
    "zero_overlap_count",
)
_RATES = ("empty_gt_false_positive_rate", "empty_gt_mean_foreground_fraction")
_RESOURCE_FIELDS = (
    "parameters",
    "trainable_parameters",
    "conv_linear_macs_per_image",
    "conv_linear_flops_per_image",
    "inference_ms_batch1",
)
_WARNINGS = [
    "Best epochs and BFS thresholds were selected on the validation selection set, "
    "not the test set. Test results must not be used to reselect runs or thresholds.",
    "This is an internal Case-grouped split, not external validation; Case grouping "
    "does not verify clinical patient identity. BUS-BRA has been used for training.",
    "n=3 training seeds is small. Mean/sample SD and paired seed differences are "
    "descriptive only, not tests of statistical significance or clinical validity.",
    "The maximum training budget was shared, but shorter early stops mean unequal "
    "actual epochs and compute; compare the recorded per-run budgets.",
    "BUS-BRA has no empty GT: empty-GT rates are null/N/A, not zero or evidence "
    "of robustness to negative images.",
    "HD95 is in original-image pixels, finite-only; one-empty failures and missing "
    "distances are reported separately, never replaced with zero.",
    "MPS memory is the maximum of sampled batch-end snapshots, not a true allocator "
    "or full-system peak. macOS RSS is a process-lifetime peak, not run-isolated.",
    "Conv/ConvTranspose/Linear nominal MACs exclude normalization, activations, "
    "pooling, interpolation, softmax and fusion; reported FLOPs = 2*MACs, not all operators.",
    "Expert indices and dilation are architectural labels, not established medical "
    "semantics. collapse_warning=false does not prove absence of expert dominance.",
]


def _number(value: object, label: str, *, nullable: bool = False) -> None:
    if value is None and nullable:
        return
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value < 0
    ):
        raise ValueError(f"{label} must be a nonnegative finite number")


def _integer(value: object, label: str, minimum: int = 0) -> None:
    if type(value) is not int or value < minimum:
        raise ValueError(f"{label} must be an integer >= {minimum}")


def _stats(values: list) -> dict:
    """Finite/null seed values only; SD is undefined for fewer than two seeds."""
    finite = [value for value in values if value is not None]
    return {
        "mean": mean(finite) if finite else None,
        "sample_std": stdev(finite) if len(finite) > 1 else None,
        "n": len(finite),
        "missing_seed_count": len(values) - len(finite),
    }


def _validate_aggregate(aggregate: dict, count: int | None = None) -> None:
    for key in _COUNTS:
        _integer(aggregate[key], key)
    n = aggregate["image_count"]
    if count is not None and n != count:
        raise ValueError("Aggregate image_count differs from evaluation image_count")
    if any(aggregate[key] > n for key in _COUNTS):
        raise ValueError("Aggregate count exceeds image_count")
    positive = aggregate["positive_cohort"]
    _integer(positive["image_count"], "positive_cohort.image_count")
    if positive["image_count"] + aggregate["empty_gt_count"] != n:
        raise ValueError("Positive and empty GT cohort counts do not partition images")
    for cohort in (aggregate, positive):
        for metric in _METRICS[:-1]:
            value = cohort[f"macro_{metric}"]
            _number(value, metric, nullable=cohort["image_count"] == 0)
            if (cohort["image_count"] == 0 and value is not None) or (
                value is not None and value > 1
            ):
                raise ValueError(
                    "Empty cohort metrics must be null; scores must be <= 1"
                )
    if (
        aggregate["hd95_finite_count"]
        + aggregate["one_empty_count"]
        + aggregate["hd95_missing_count"]
        != n
        or aggregate["both_empty_count"] > aggregate["hd95_finite_count"]
    ):
        raise ValueError("HD95 finite/failure/missing counts are inconsistent")
    distance = aggregate["macro_hd95_px"]
    _number(distance, "macro_hd95_px", nullable=aggregate["hd95_finite_count"] == 0)
    if aggregate["hd95_finite_count"] == 0 and distance is not None:
        raise ValueError("No finite HD95 observations requires null macro_hd95_px")
    empty = aggregate["empty_gt_count"]
    for key in _RATES:
        _number(aggregate[key], key, nullable=empty == 0)
        if (empty == 0 and aggregate[key] is not None) or (
            aggregate[key] is not None and aggregate[key] > 1
        ):
            raise ValueError("Empty GT rates must be null for absent cohorts and <= 1")
    if aggregate["empty_gt_false_positive_count"] > empty:
        raise ValueError("Empty GT false positives exceed the empty GT cohort")
    if not (
        aggregate["prediction_empty_failure_count"]
        <= aggregate["zero_overlap_count"]
        <= positive["image_count"]
    ):
        raise ValueError("Positive-GT failure counts are inconsistent")


def _validate_routing(routing: dict) -> None:
    for key in ("mean_weights", "argmax_usage", "weight_std"):
        if not isinstance(routing[key], list) or len(routing[key]) != 3:
            raise ValueError(f"routing.{key} must contain three numbers")
        for value in routing[key]:
            _number(value, f"routing.{key}")
            if value > 1:
                raise ValueError("Routing probabilities/std must be <= 1")
    for key in ("mean_weights", "argmax_usage"):
        if not math.isclose(sum(routing[key]), 1, abs_tol=1e-6):
            raise ValueError(f"routing.{key} must sum to one")
    for key in ("mean_entropy", "normalized_entropy"):
        _number(routing[key], f"routing.{key}")
    if (
        routing["mean_entropy"] > math.log(3) + 1e-6
        or routing["normalized_entropy"] > 1 + 1e-6
    ):
        raise ValueError("Routing entropy exceeds three-expert maximum")
    if type(routing["collapse_warning"]) is not bool:
        raise ValueError("routing.collapse_warning must be boolean")


def _validate_runs(runs: list[dict]) -> None:
    if not isinstance(runs, list) or len(runs) != 12:
        raise ValueError("Exactly 12 records are required: E0--E3 x seeds 42/43/44")
    seen = set()
    strata_counts = {}
    for run in runs:
        experiment, seed = run["experiment"], run["seed"]
        _integer(seed, "seed")
        if experiment not in _EXPERIMENTS or seed not in _SEEDS:
            raise ValueError("Unexpected experiment or seed in the frozen grid")
        if (experiment, seed) in seen:
            raise ValueError("Duplicate experiment/seed record")
        seen.add((experiment, seed))
        for key in ("best_epoch", "trained_epochs", "bfs_min_size"):
            _integer(run[key], key, minimum=1)
        if run["best_epoch"] > run["trained_epochs"] or run["trained_epochs"] > 30:
            raise ValueError("Best/actual epoch counts violate the frozen budget")
        if run["bfs_min_size"] not in (1, 16, 64, 256):
            raise ValueError("BFS threshold is not a frozen selection candidate")
        training = run["training"]
        if (
            training["status"] != "completed"
            or training.get("pilot", False)
            or training["experiment"] != experiment
            or training["seed"] != seed
            or training["epochs"] != run["trained_epochs"]
            or training["best_epoch"] != run["best_epoch"]
        ):
            raise ValueError("Training result does not match the completed formal run")
        _number(training["training_wall_seconds"], "training_wall_seconds")
        for key in _RESOURCE_FIELDS:
            _number(training["resources"][key], key)
        for key, value in training["observed_memory_maxima"].items():
            _number(value, key)
        test = run["test"]
        _integer(test["image_count"], "test.image_count")
        if test["image_count"] != 287:
            raise ValueError("The frozen test cohort must contain all 287 images")
        expected = {"raw", f"bfs_{run['bfs_min_size']}"}
        if set(test["variants"]) != expected or set(test["stratified"]) != expected:
            raise ValueError(
                "Expected exactly raw and the selected bfs_<min_size> keys"
            )
        for variant in expected:
            _validate_aggregate(test["variants"][variant], test["image_count"])
            if test["variants"][variant]["empty_gt_count"] != 0:
                raise ValueError("Frozen BUS-BRA test cohort has no empty GT")
            strata = test["stratified"][variant]
            if set(strata) != {"size", "boundary"}:
                raise ValueError("Expected size and boundary stratification")
            for dimension, groups in strata.items():
                if not groups:
                    raise ValueError(
                        "Stratification must include its predeclared groups"
                    )
                counts = {name: group["image_count"] for name, group in groups.items()}
                if dimension in strata_counts and counts != strata_counts[dimension]:
                    raise ValueError(
                        "Stratification groups/counts differ between runs or variants"
                    )
                strata_counts[dimension] = counts
                for aggregate in groups.values():
                    _validate_aggregate(aggregate)
                    if aggregate["empty_gt_count"] != 0:
                        raise ValueError("Frozen BUS-BRA strata have no empty GT")
                if sum(group["image_count"] for group in groups.values()) != 287:
                    raise ValueError("Stratification must retain all test images")
        if test["routing"] is not None:
            _validate_routing(test["routing"])
        elif experiment == "E3":
            raise ValueError("E3 routing summary is required for every seed")
    if seen != {(experiment, seed) for experiment in _EXPERIMENTS for seed in _SEEDS}:
        raise ValueError("Missing experiment/seed in the frozen grid")


def _aggregate_seeds(aggregates: list[dict]) -> dict:
    return {
        "metrics": {
            metric: _stats([item[f"macro_{metric}"] for item in aggregates])
            for metric in _METRICS
        },
        "counts": {
            key: {
                **_stats([item[key] for item in aggregates]),
                "sum_across_seeds": sum(item[key] for item in aggregates),
            }
            for key in _COUNTS
        },
        "positive_cohort": {
            "image_count": _stats(
                [item["positive_cohort"]["image_count"] for item in aggregates]
            ),
            **{
                metric: _stats(
                    [item["positive_cohort"][f"macro_{metric}"] for item in aggregates]
                )
                for metric in _METRICS[:-1]
            },
        },
        **{key: _stats([item[key] for item in aggregates]) for key in _RATES},
    }


def _resources(runs: list[dict]) -> dict:
    values = {
        "best_epoch": [run["best_epoch"] for run in runs],
        "trained_epochs": [run["trained_epochs"] for run in runs],
        "training_wall_seconds": [
            run["training"]["training_wall_seconds"] for run in runs
        ],
        **{
            key: [run["training"]["resources"][key] for run in runs]
            for key in _RESOURCE_FIELDS
        },
    }
    memory_keys = sorted(
        {key for run in runs for key in run["training"]["observed_memory_maxima"]}
    )
    return {
        **{key: _stats(value) for key, value in values.items()},
        "training_wall_seconds_total": sum(values["training_wall_seconds"]),
        "observed_memory_maxima": {
            key: {
                **_stats(
                    [run["training"]["observed_memory_maxima"].get(key) for run in runs]
                ),
                "maximum_observed": max(
                    run["training"]["observed_memory_maxima"].get(key, 0)
                    for run in runs
                ),
            }
            for key in memory_keys
        },
    }


def _routing(runs: list[dict]) -> dict:
    routed = [run for run in runs if run["experiment"] == "E3"]
    favored = {}
    warnings = []
    for key in ("mean_weights", "argmax_usage"):
        winners = []
        for run in routed:
            values = run["test"]["routing"][key]
            maxima = [
                index for index, value in enumerate(values) if value == max(values)
            ]
            winners.append(maxima[0] if len(maxima) == 1 else None)
        consistent = (
            winners[0] if winners[0] is not None and len(set(winners)) == 1 else None
        )
        favored[key] = consistent
        if consistent is not None:
            warnings.append(
                f"E3 consistently favored expert {consistent} by {key} in all three seeds; "
                "this may indicate dominance even when every collapse_warning is false "
                "and max mean weight is below 0.9. It does not establish medical semantics."
            )
    return {
        "expert_indexing": "zero-based (0, 1, 2)",
        "per_seed": [{"seed": run["seed"], **run["test"]["routing"]} for run in routed],
        "consistently_favored_expert": favored,
        "warnings": warnings,
    }


def _format(value: object) -> str:
    if value is None:
        return "N/A"
    # Keep actual integer parameter/MAC/memory counts exact in the report.
    return f"{value:.6g}" if isinstance(value, float) else str(value)


def _mean_sd(stats: dict) -> str:
    return f"{_format(stats['mean'])} ± {_format(stats['sample_std'])} (n={stats['n']})"


def _table(headers: list[str], rows: list[list]) -> str:
    return "\n".join(
        [
            "| " + " | ".join(headers) + " |",
            "| " + " | ".join(["---"] * len(headers)) + " |",
        ]
        + ["| " + " | ".join(_format(value) for value in row) + " |" for row in rows]
    )


def _report(summary: dict) -> str:
    lines = [
        "# Frozen MoE-U-Net research evaluation",
        "",
        "Non-diagnostic research only. Complete E0–E3 × seeds 42/43/44; 287 test images per run. "
        "No best-seed selection. All means are equally weighted seed macro means; ± is SAMPLE SD (ddof=1). "
        "Null/undefined entries are N/A. HD95 n is the number of seeds with a finite seed mean, "
        "not the number of images. Image denominators/failures appear separately.",
        "",
        "## Limitations and accounting",
        *[f"- {warning}" for warning in summary["warnings"]],
        "",
        "## Test macro metrics",
        _table(
            [
                "Experiment",
                "Variant",
                "Dice",
                "IoU",
                "Precision",
                "Recall",
                "HD95 (px; finite-only)",
            ],
            [
                [
                    experiment,
                    variant,
                    *[_mean_sd(item["metrics"][metric]) for metric in _METRICS],
                ]
                for experiment, group in summary["experiments"].items()
                for variant, item in group["variants"].items()
            ],
        ),
        "",
        "## Every seed: failures and finite HD95 denominators",
        "Zero overlap includes empty predictions on positive GT. Counts across seeds are repeated "
        "evaluations of the same images, not distinct patients.",
        _table(
            [
                "Experiment",
                "Seed",
                "Variant",
                "HD95 finite images",
                "One-empty failures",
                "HD95 missing",
                "Empty prediction failures",
                "Zero intersection",
                "Empty GT FP rate",
            ],
            [
                [
                    run["experiment"],
                    run["seed"],
                    canonical,
                    aggregate["hd95_finite_count"],
                    aggregate["one_empty_count"],
                    aggregate["hd95_missing_count"],
                    aggregate["prediction_empty_failure_count"],
                    aggregate["zero_overlap_count"],
                    aggregate["empty_gt_false_positive_rate"],
                ]
                for run in summary["runs"]
                for canonical, aggregate in _variants(run).items()
            ],
        ),
        "",
        "## Actual per-run resources and selection",
        "Parameter counts and nominal Conv/ConvTranspose/Linear MACs/FLOPs are actual recorded values. "
        "Timing: 3 warmup + 10 synchronized batch1 model-only forwards, no IO/preprocessing. "
        "Training wall seconds are per-run totals, not a sum of selected epochs.",
        _table(
            [
                "Experiment",
                "Seed",
                "Best epoch",
                "Actual epochs",
                "Selected BFS pixels",
                "Training wall s",
                "Parameters",
                "Trainable",
                "MACs/image",
                "2*MAC FLOPs/image",
                "Inference ms batch1",
            ],
            [
                [
                    run["experiment"],
                    run["seed"],
                    run["best_epoch"],
                    run["trained_epochs"],
                    run["bfs_min_size"],
                    run["training"]["training_wall_seconds"],
                    *[run["training"]["resources"][key] for key in _RESOURCE_FIELDS],
                ]
                for run in summary["runs"]
            ],
        ),
        "",
        "### Observed memory maxima (bytes; sampled MPS, not true peak)",
        _table(
            ["Experiment", "Seed", "Observation", "Bytes"],
            [
                [run["experiment"], run["seed"], key, value]
                for run in summary["runs"]
                for key, value in sorted(
                    run["training"]["observed_memory_maxima"].items()
                )
            ],
        ),
        "",
        "### Resource means ± sample SD across seeds",
        _table(
            [
                "Experiment",
                "Resource",
                "Mean ± sample SD",
                "Total wall s / maximum observed memory",
            ],
            [
                [
                    experiment,
                    key,
                    _mean_sd(stats),
                    group["resources"]["training_wall_seconds_total"]
                    if key == "training_wall_seconds"
                    else None,
                ]
                for experiment, group in summary["experiments"].items()
                for key, stats in group["resources"].items()
                if isinstance(stats, dict) and "mean" in stats
            ]
            + [
                [experiment, key, _mean_sd(stats), stats["maximum_observed"]]
                for experiment, group in summary["experiments"].items()
                for key, stats in group["resources"]["observed_memory_maxima"].items()
            ],
        ),
        "",
        "## Paired raw Dice differences (descriptive only)",
        _table(
            ["Contrast", "Seed 42", "Seed 43", "Seed 44", "Mean ± sample SD"],
            [
                [
                    contrast,
                    *[item["difference"] for item in result["per_seed"]],
                    _mean_sd(result),
                ]
                for contrast, result in summary["paired_raw_dice_differences"].items()
            ],
        ),
        "",
        "## E3 routing, every seed",
        "Entropy uses natural logarithms. Argmax usage is an image fraction, not soft weight; "
        "ties select the first expert. A false >0.9 mean-weight collapse flag does not rule out dominance.",
        _table(
            [
                "Seed",
                "Mean weights [0,1,2]",
                "Mean entropy",
                "Normalized entropy",
                "Argmax usage [0,1,2]",
                "collapse_warning",
            ],
            [
                [
                    item["seed"],
                    item["mean_weights"],
                    item["mean_entropy"],
                    item["normalized_entropy"],
                    item["argmax_usage"],
                    str(item["collapse_warning"]).lower(),
                ]
                for item in summary["routing"]["per_seed"]
            ],
        ),
        "",
        "## Predeclared morphology strata (not medical semantics)",
        "Empty strata remain N/A. Rules were frozen before test; no test-dependent regrouping.",
        _table(
            [
                "Experiment",
                "Variant",
                "Dimension",
                "Group",
                "Images/seed",
                "Dice",
                "IoU",
                "Precision",
                "Recall",
                "HD95 (px; finite-only)",
            ],
            [
                [
                    experiment,
                    variant,
                    dimension,
                    name,
                    _mean_sd(item["counts"]["image_count"]),
                    *[_mean_sd(item["metrics"][metric]) for metric in _METRICS],
                ]
                for experiment, group in summary["experiments"].items()
                for variant, strata in group["stratified"].items()
                for dimension, groups in strata.items()
                for name, item in groups.items()
            ],
        ),
        "",
        "Full original per-run training/test summaries, stratified failure counts and all nulls "
        "are retained in summary.json. summary.csv contains all seed and cross-seed overall "
        "raw/bfs rows; count totals repeat the same test cohort across seeds. No plots or selected examples.",
    ]
    return "\n".join(lines) + "\n"


def _variants(run: dict) -> dict:
    return {
        "raw": run["test"]["variants"]["raw"],
        "bfs": run["test"]["variants"][f"bfs_{run['bfs_min_size']}"],
    }


def _csv(summary: dict) -> str:
    rows = []
    for experiment, group in summary["experiments"].items():
        for variant, aggregate in group["variants"].items():
            rows.append(
                _csv_row(
                    "cross_seed",
                    experiment,
                    None,
                    variant,
                    aggregate,
                    group["resources"],
                )
            )
    for run in summary["runs"]:
        for variant, aggregate in _variants(run).items():
            row = _csv_row(
                "seed",
                run["experiment"],
                run["seed"],
                variant,
                _aggregate_seeds([aggregate]),
                _resources([run]),
            )
            row["bfs_min_size"] = run["bfs_min_size"] if variant == "bfs" else "N/A"
            rows.append(row)
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue()


def _csv_row(
    kind: str,
    experiment: str,
    seed: int | None,
    variant: str,
    aggregate: dict,
    resources: dict,
) -> dict:
    row = {
        "row_type": kind,
        "experiment": experiment,
        "seed": seed,
        "variant": variant,
        "bfs_min_size": None,
    }
    for key, stats in {
        **aggregate["metrics"],
        **aggregate["counts"],
        **{key: aggregate[key] for key in _RATES},
    }.items():
        for field, value in stats.items():
            row[f"{key}_{field}"] = value
    for key, stats in resources.items():
        if key == "observed_memory_maxima":
            # Different devices may expose different memory keys; retain them without
            # inventing zeros or creating inconsistent CSV columns.
            row[key] = json.dumps(stats, sort_keys=True, allow_nan=False)
        elif isinstance(stats, dict):
            for field, value in stats.items():
                row[f"{key}_{field}"] = value
        else:
            row[key] = stats
    return {key: "N/A" if value is None else value for key, value in row.items()}


def summarize_evaluations(run_results: list[dict], output: Path) -> dict:
    """Write summary.json, summary.csv and report.md into a NEW directory only.

    Requires the complete formal grid, selected raw/bfs keys, 287 images per run,
    matching original training results, and all strata. Raises ValueError for
    malformed/incomplete records and FileExistsError for any existing output.
    Does not mutate inputs. The returned dictionary equals summary.json.
    """
    output = Path(output)
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Refusing existing report directory: {output}")
    runs = copy.deepcopy(run_results)
    try:
        _validate_runs(runs)
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError(f"Malformed evaluation record: {error}") from error
    runs.sort(key=lambda run: (run["experiment"], run["seed"]))
    experiments = {}
    for experiment in _EXPERIMENTS:
        selected = [run for run in runs if run["experiment"] == experiment]
        experiments[experiment] = {
            "seed_count": len(selected),
            "variants": {
                variant: _aggregate_seeds([_variants(run)[variant] for run in selected])
                for variant in ("raw", "bfs")
            },
            "stratified": {},
            "resources": _resources(selected),
        }
        for variant in ("raw", "bfs"):
            per_seed = [
                run["test"]["stratified"][
                    "raw" if variant == "raw" else f"bfs_{run['bfs_min_size']}"
                ]
                for run in selected
            ]
            experiments[experiment]["stratified"][variant] = {
                dimension: {
                    name: _aggregate_seeds(
                        [strata[dimension][name] for strata in per_seed]
                    )
                    for name in sorted(per_seed[0][dimension])
                }
                for dimension in ("size", "boundary")
            }
    lookup = {(run["experiment"], run["seed"]): run for run in runs}
    paired = {}
    for after, before in (("E1", "E0"), ("E2", "E1"), ("E3", "E2"), ("E3", "E0")):
        differences = [
            lookup[after, seed]["test"]["variants"]["raw"]["macro_dice"]
            - lookup[before, seed]["test"]["variants"]["raw"]["macro_dice"]
            for seed in _SEEDS
        ]
        paired[f"{after}-{before}"] = {
            **_stats(differences),
            "per_seed": [
                {"seed": seed, "difference": value}
                for seed, value in zip(_SEEDS, differences, strict=True)
            ],
            "interpretation": "descriptive only; not statistical significance",
        }
    routing = _routing(runs)
    summary = {
        "schema_version": 1,
        "aggregation": "Unweighted seed macro means; sample SD ddof=1; nulls excluded with n/missing counts; no best-seed selection",
        "experiments": experiments,
        "paired_raw_dice_differences": paired,
        "routing": routing,
        "warnings": [*_WARNINGS, *routing["warnings"]],
        "runs": runs,
    }
    # Render/validate everything before creating the output, including strict JSON.
    contents = {
        "summary.json": json.dumps(
            summary, indent=2, ensure_ascii=False, allow_nan=False
        )
        + "\n",
        "summary.csv": _csv(summary),
        "report.md": _report(summary),
    }
    output.mkdir(parents=True, exist_ok=False)
    for filename, content in contents.items():
        with (output / filename).open("x", encoding="utf-8", newline="") as stream:
            stream.write(content)
    return summary
