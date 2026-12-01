"""Synthetic summary reporting only: no dataset, checkpoints or test scoring."""

import copy
import csv
import json
import math
from statistics import mean, stdev

import pytest
from moe_unet_research.metrics import aggregate_metrics
from moe_unet_research.reporting import summarize_evaluations


def _aggregate(dice, hd95_value=4.0):
    # Positive GT rows with one empty prediction, another zero intersection,
    # one missing HD95, and finite distances on the remaining images.
    def row(score):
        tp = round(score * 100)
        return {
            "dice": tp / 100,
            "iou": tp / (200 - tp),
            "precision": tp / 100,
            "recall": tp / 100,
            "tp": tp,
            "fp": 100 - tp,
            "fn": 100 - tp,
            "tn": 800 + tp,
            "target_pixels": 100,
            "predicted_pixels": 100,
            "image_pixels": 1000,
            "hd95_px": hd95_value,
            "hd95_status": "finite",
        }

    rows = [row(dice) for _ in range(287)]
    rows[0].update(
        dice=0.0,
        iou=0.0,
        precision=0.0,
        recall=0.0,
        tp=0,
        fp=0,
        fn=100,
        tn=900,
        predicted_pixels=0,
        hd95_px=None,
        hd95_status="one_empty",
    )
    rows[1] = row(0)
    del rows[2]["hd95_px"]
    del rows[2]["hd95_status"]
    return aggregate_metrics(rows)


@pytest.fixture
def records():
    results = []
    for experiment_index in range(4):
        experiment = f"E{experiment_index}"
        for index, seed in enumerate((42, 43, 44)):
            best_epoch = 5 + index
            epochs = 13 + index
            bfs_size = (1, 16, 256)[index]
            raw = _aggregate(0.4 + index * 0.1 + experiment_index * 0.03, 4.0 + index)
            bfs = _aggregate(0.42 + index * 0.1 + experiment_index * 0.03, 3.0 + index)
            variants = {"raw": raw, f"bfs_{bfs_size}": bfs}
            routing = None
            if experiment_index >= 2:
                weights = [0.2, 0.3, 0.5] if experiment_index == 3 else [1 / 3] * 3
                entropy = -sum(value * math.log(value) for value in weights)
                routing = {
                    "mean_weights": weights,
                    "mean_entropy": entropy,
                    "normalized_entropy": entropy / math.log(3),
                    "argmax_usage": [0.0, 0.0, 1.0]
                    if experiment_index == 3
                    else [1.0, 0.0, 0.0],
                    "weight_std": [0.01, 0.01, 0.01]
                    if experiment_index == 3
                    else [0.0] * 3,
                    "collapse_warning": False,
                }
            results.append(
                {
                    "experiment": experiment,
                    "seed": seed,
                    "best_epoch": best_epoch,
                    "trained_epochs": epochs,
                    "bfs_min_size": bfs_size,
                    "test": {
                        "variants": variants,
                        "routing": routing,
                        "stratified": {
                            variant: {
                                "size": {
                                    "small": aggregate_metrics([]),
                                    "middle": aggregate_metrics([]),
                                    "large": copy.deepcopy(aggregate),
                                },
                                "boundary": {
                                    "ordinary": copy.deepcopy(aggregate),
                                    "complex": aggregate_metrics([]),
                                },
                            }
                            for variant, aggregate in variants.items()
                        },
                        "image_count": 287,
                    },
                    "training": {
                        "status": "completed",
                        "experiment": experiment,
                        "seed": seed,
                        "pilot": False,
                        "epochs": epochs,
                        "best_epoch": best_epoch,
                        "best_val_raw_macro_dice": 0.6,
                        "training_wall_seconds": 100.0 + index * 10,
                        "observed_memory_maxima": {
                            "process_lifetime_peak_rss_bytes_macos": 4000000 + index,
                            "mps_allocated_bytes": 2000000 + index,
                            "mps_driver_bytes": 3000000 + index,
                        },
                        "memory_note": "MPS maximum of batch-end snapshots, not exact allocator/full-system peak; RSS is process-lifetime macOS ru_maxrss",
                        "test_used": False,
                        "resources": {
                            "parameters": 1000 + experiment_index * 100,
                            "trainable_parameters": 1000 + experiment_index * 100,
                            "conv_linear_macs_per_image": 2000 + experiment_index * 100,
                            "conv_linear_flops_per_image": 4000
                            + experiment_index * 200,
                            "flop_convention": "2*MAC; Conv2d/ConvTranspose2d/Linear only; nominal padded kernels",
                            "inference_ms_batch1": 2.0 + index,
                            "timing_protocol": "3 warmup + 10 synchronized model-only batch1 forwards; no IO/preprocess",
                        },
                    },
                }
            )
    return results


def test_complete_grid_sample_sd_preservation_and_files(records, tmp_path):
    original = copy.deepcopy(records)
    output = tmp_path / "new" / "report"
    summary = summarize_evaluations(list(reversed(records)), output)
    assert records == original
    assert {path.name for path in output.iterdir()} == {
        "summary.json",
        "summary.csv",
        "report.md",
    }
    assert json.loads((output / "summary.json").read_text()) == summary
    assert summary["runs"] == records
    assert len(summary["runs"]) == 12
    for experiment in ("E0", "E1", "E2", "E3"):
        group_runs = [
            record for record in records if record["experiment"] == experiment
        ]
        group = summary["experiments"][experiment]
        assert set(group["variants"]) == {"raw", "bfs"}
        assert group["seed_count"] == 3
        for variant in ("raw", "bfs"):
            values = [
                run["test"]["variants"][
                    "raw" if variant == "raw" else f"bfs_{run['bfs_min_size']}"
                ]
                for run in group_runs
            ]
            for metric in ("dice", "iou", "precision", "recall", "hd95_px"):
                numbers = [value[f"macro_{metric}"] for value in values]
                result = group["variants"][variant]["metrics"][metric]
                assert result["mean"] == pytest.approx(mean(numbers))
                assert result["sample_std"] == pytest.approx(stdev(numbers))
                assert result["n"] == 3
                assert result["missing_seed_count"] == 0
            # Distinguish sample SD from population SD explicitly.
            assert group["variants"][variant]["metrics"]["hd95_px"][
                "sample_std"
            ] == pytest.approx(1.0)
    with (output / "summary.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 32
    assert len([row for row in rows if row["row_type"] == "seed"]) == 24
    assert {row["variant"] for row in rows} == {"raw", "bfs"}
    aggregate = next(
        row
        for row in rows
        if row["row_type"] == "cross_seed"
        and row["experiment"] == "E0"
        and row["variant"] == "raw"
    )
    assert float(aggregate["hd95_px_sample_std"]) == pytest.approx(1.0)
    assert aggregate["empty_gt_false_positive_rate_mean"] == "N/A"
    assert aggregate["hd95_finite_count_sum_across_seeds"] == str(285 * 3)


def test_null_strata_hd95_failure_counts_and_seed_denominators(records, tmp_path):
    # No finite distances in one seed, with a physically possible all-empty
    # prediction aggregate. Null must not turn into a zero-distance seed.
    failed = records[0]["test"]["variants"]["raw"]
    failed.update(
        macro_dice=0.0,
        macro_iou=0.0,
        macro_precision=0.0,
        macro_recall=0.0,
        macro_hd95_px=None,
        hd95_finite_count=0,
        one_empty_count=287,
        hd95_missing_count=0,
        prediction_empty_failure_count=287,
        zero_overlap_count=287,
    )
    for metric in ("dice", "iou", "precision", "recall"):
        failed["positive_cohort"][f"macro_{metric}"] = 0.0
    records[0]["test"]["stratified"]["raw"]["size"]["large"] = copy.deepcopy(failed)
    records[0]["test"]["stratified"]["raw"]["boundary"]["ordinary"] = copy.deepcopy(
        failed
    )
    summary = summarize_evaluations(records, tmp_path / "report")
    raw = summary["experiments"]["E0"]["variants"]["raw"]
    assert raw["metrics"]["hd95_px"] == {
        "mean": 5.5,
        "sample_std": pytest.approx(math.sqrt(0.5)),
        "n": 2,
        "missing_seed_count": 1,
    }
    assert raw["counts"]["hd95_finite_count"]["sum_across_seeds"] == 570
    assert raw["counts"]["one_empty_count"]["sum_across_seeds"] == 289
    assert raw["counts"]["hd95_missing_count"]["sum_across_seeds"] == 2
    assert raw["counts"]["zero_overlap_count"]["sum_across_seeds"] == 291
    assert raw["empty_gt_false_positive_rate"]["mean"] is None
    assert raw["empty_gt_false_positive_rate"]["n"] == 0
    empty = summary["experiments"]["E0"]["stratified"]["raw"]["size"]["small"]
    assert empty["metrics"]["dice"]["mean"] is None
    assert empty["metrics"]["hd95_px"]["sample_std"] is None
    assert empty["metrics"]["hd95_px"]["missing_seed_count"] == 3
    assert empty["positive_cohort"]["dice"]["mean"] is None
    assert summary["runs"][0]["test"]["variants"]["raw"] == failed
    text = (tmp_path / "report" / "report.md").read_text()
    assert "N/A" in text
    assert "287" in text


def test_no_finite_hd95_in_any_seed_stays_null(records, tmp_path):
    for run in records:
        for aggregate in run["test"]["variants"].values():
            aggregate.update(
                macro_hd95_px=None,
                hd95_finite_count=0,
                one_empty_count=1,
                hd95_missing_count=286,
            )
    summary = summarize_evaluations(records, tmp_path / "report")
    assert summary["experiments"]["E3"]["variants"]["bfs"]["metrics"]["hd95_px"] == {
        "mean": None,
        "sample_std": None,
        "n": 0,
        "missing_seed_count": 3,
    }


def test_one_finite_hd95_seed_has_no_sample_sd(records, tmp_path):
    for run in records[:2]:
        run["test"]["variants"]["raw"].update(
            macro_hd95_px=None,
            hd95_finite_count=0,
            one_empty_count=1,
            hd95_missing_count=286,
        )
    summary = summarize_evaluations(records, tmp_path / "report")
    assert summary["experiments"]["E0"]["variants"]["raw"]["metrics"]["hd95_px"] == {
        "mean": 6.0,
        "sample_std": None,
        "n": 1,
        "missing_seed_count": 2,
    }


def test_argmax_dominance_is_reported_without_consistent_soft_weight_winner(
    records, tmp_path
):
    for run in records[-3:]:
        run["test"]["routing"]["mean_weights"] = {
            42: [0.5, 0.2, 0.3],
            43: [0.2, 0.5, 0.3],
            44: [0.2, 0.3, 0.5],
        }[run["seed"]]
    summary = summarize_evaluations(records, tmp_path / "report")
    assert summary["routing"]["consistently_favored_expert"] == {
        "mean_weights": None,
        "argmax_usage": 2,
    }
    assert any(
        "by argmax_usage" in warning for warning in summary["routing"]["warnings"]
    )


def test_all_paired_differences_use_seed_matching_not_best_seed(records, tmp_path):
    # Crossovers ensure subtracting group best scores cannot accidentally pass.
    for index, run in enumerate(records):
        run["test"]["variants"]["raw"]["macro_dice"] = [
            0.95,
            0.2,
            0.6,
            0.5,
            0.9,
            0.3,
            0.4,
            0.4,
            0.8,
            0.6,
            0.7,
            0.2,
        ][index]
    summary = summarize_evaluations(records[3:] + records[:3], tmp_path / "report")
    by_key = {(run["experiment"], run["seed"]): run for run in records}
    paired = summary["paired_raw_dice_differences"]
    assert set(paired) == {"E1-E0", "E2-E1", "E3-E2", "E3-E0"}
    for contrast, result in paired.items():
        after, before = contrast.split("-")
        expected = [
            by_key[after, seed]["test"]["variants"]["raw"]["macro_dice"]
            - by_key[before, seed]["test"]["variants"]["raw"]["macro_dice"]
            for seed in (42, 43, 44)
        ]
        assert [item["seed"] for item in result["per_seed"]] == [42, 43, 44]
        assert [item["difference"] for item in result["per_seed"]] == pytest.approx(
            expected
        )
        assert result["mean"] == pytest.approx(mean(expected))
        assert result["sample_std"] == pytest.approx(stdev(expected))
        assert result["n"] == 3
        assert "not statistical significance" in result["interpretation"]
    assert summary["experiments"]["E0"]["variants"]["raw"]["metrics"]["dice"][
        "mean"
    ] == pytest.approx((0.95 + 0.2 + 0.6) / 3)


def test_actual_resources_all_runs_and_low_weight_dominance_warning(records, tmp_path):
    summary = summarize_evaluations(records, tmp_path / "report")
    resources = summary["experiments"]["E3"]["resources"]
    assert resources["parameters"]["mean"] == 1300
    assert resources["conv_linear_macs_per_image"]["mean"] == 2300
    assert resources["trained_epochs"]["mean"] == 14
    assert resources["trained_epochs"]["sample_std"] == 1
    assert resources["training_wall_seconds_total"] == 330
    assert (
        resources["observed_memory_maxima"]["mps_allocated_bytes"]["maximum_observed"]
        == 2000002
    )
    routing = summary["routing"]
    assert [item["seed"] for item in routing["per_seed"]] == [42, 43, 44]
    assert routing["consistently_favored_expert"] == {
        "mean_weights": 2,
        "argmax_usage": 2,
    }
    assert all(item["collapse_warning"] is False for item in routing["per_seed"])
    assert all(max(item["mean_weights"]) < 0.9 for item in routing["per_seed"])
    assert any(
        "consistently favored expert 2" in warning for warning in summary["warnings"]
    )
    text = (tmp_path / "report" / "report.md").read_text()
    for warning in (
        "selection set",
        "not external validation",
        "n=3",
        "shorter early stops",
        "no empty GT",
        "not a true allocator",
        "exclude normalization",
        "not established medical semantics",
        "does not prove absence",
    ):
        assert warning in text
    for section in (
        "Actual per-run resources",
        "Every seed",
        "Paired raw Dice",
        "E3 routing",
        "Predeclared morphology strata",
    ):
        assert section in text


def test_missing_memory_observations_not_imputed_as_zero(records, tmp_path):
    del records[0]["training"]["observed_memory_maxima"]["mps_driver_bytes"]
    summary = summarize_evaluations(records, tmp_path / "report")
    memory = summary["experiments"]["E0"]["resources"]["observed_memory_maxima"][
        "mps_driver_bytes"
    ]
    assert memory["n"] == 2
    assert memory["missing_seed_count"] == 1
    assert memory["mean"] == 3000001.5


@pytest.mark.parametrize(
    "kind",
    [
        "missing_seed",
        "missing_group",
        "duplicate",
        "unexpected_seed",
        "unexpected_group",
    ],
)
def test_reject_incomplete_or_duplicate_grid(records, tmp_path, kind):
    if kind == "missing_seed":
        records.pop()
    elif kind == "missing_group":
        records[:] = [run for run in records if run["experiment"] != "E2"]
    elif kind == "duplicate":
        records[-1] = copy.deepcopy(records[-2])
    elif kind == "unexpected_seed":
        records[-1]["seed"] = 45
    else:
        records[-1]["experiment"] = "E4"
    with pytest.raises(ValueError):
        summarize_evaluations(records, tmp_path / "report")
    assert not (tmp_path / "report").exists()


@pytest.mark.parametrize(
    "kind",
    [
        "generic_bfs",
        "wrong_threshold",
        "extra_candidate",
        "missing_raw",
        "bad_strata_key",
        "extra_strata_candidate",
        "bad_candidate",
    ],
)
def test_canonical_postprocessing_uses_only_selected_threshold(records, tmp_path, kind):
    run = records[0]
    variants = run["test"]["variants"]
    if kind == "generic_bfs":
        variants["bfs"] = variants.pop("bfs_1")
    elif kind == "wrong_threshold":
        variants["bfs_16"] = variants.pop("bfs_1")
    elif kind == "extra_candidate":
        variants["bfs_16"] = copy.deepcopy(variants["bfs_1"])
    elif kind == "missing_raw":
        variants.pop("raw")
    elif kind == "bad_strata_key":
        run["test"]["stratified"]["bfs"] = run["test"]["stratified"].pop("bfs_1")
    elif kind == "extra_strata_candidate":
        run["test"]["stratified"]["bfs_16"] = copy.deepcopy(
            run["test"]["stratified"]["bfs_1"]
        )
    else:
        run["bfs_min_size"] = 1024
    with pytest.raises(ValueError):
        summarize_evaluations(records, tmp_path / "report")
    assert not (tmp_path / "report").exists()


@pytest.mark.parametrize(
    "kind",
    [
        "failed_training",
        "pilot",
        "epochs",
        "best_epoch",
        "missing_field",
        "short_cohort",
        "hd95_counts",
        "hd95_null",
        "nonfinite",
        "empty_rate_zero",
        "stratum_group",
        "stratum_count",
        "no_routing",
    ],
)
def test_reject_malformed_records_before_creating_output(records, tmp_path, kind):
    run = records[-1]
    if kind == "failed_training":
        run["training"]["status"] = "failed"
    elif kind == "pilot":
        run["training"]["pilot"] = True
    elif kind == "epochs":
        run["trained_epochs"] += 1
    elif kind == "best_epoch":
        run["best_epoch"] = 100
    elif kind == "missing_field":
        del run["training"]["resources"]["parameters"]
    elif kind == "short_cohort":
        run["test"]["image_count"] = 286
    elif kind == "hd95_counts":
        run["test"]["variants"]["raw"]["hd95_finite_count"] = 287
    elif kind == "hd95_null":
        run["test"]["variants"]["raw"]["macro_hd95_px"] = None
    elif kind == "nonfinite":
        run["test"]["variants"]["raw"]["macro_dice"] = float("nan")
    elif kind == "empty_rate_zero":
        run["test"]["variants"]["raw"]["empty_gt_false_positive_rate"] = 0
    elif kind == "stratum_group":
        run["test"]["stratified"]["raw"]["size"]["other"] = run["test"]["stratified"][
            "raw"
        ]["size"].pop("small")
    elif kind == "stratum_count":
        run["test"]["stratified"]["raw"]["size"]["large"] = aggregate_metrics([])
    else:
        run["test"]["routing"] = None
    with pytest.raises(ValueError):
        summarize_evaluations(records, tmp_path / "report")
    assert not (tmp_path / "report").exists()


@pytest.mark.parametrize("kind", ["directory", "file", "symlink", "dangling_symlink"])
def test_no_overwrite_even_empty_directory_or_symlink(records, tmp_path, kind):
    output = tmp_path / "report"
    if kind == "directory":
        output.mkdir()
    elif kind == "file":
        output.write_text("retain me")
    else:
        target = tmp_path / "target"
        if kind == "symlink":
            target.mkdir()
        output.symlink_to(target, target_is_directory=True)
    with pytest.raises(FileExistsError):
        summarize_evaluations(records, output)
    if kind == "file":
        assert output.read_text() == "retain me"
    elif kind == "directory":
        assert list(output.iterdir()) == []
    else:
        assert output.is_symlink()


def test_repeated_reporting_refused_without_changing_outputs(records, tmp_path):
    output = tmp_path / "report"
    summarize_evaluations(records, output)
    before = {path.name: path.read_bytes() for path in output.iterdir()}
    with pytest.raises(FileExistsError):
        summarize_evaluations(records, output)
    assert {path.name: path.read_bytes() for path in output.iterdir()} == before
