"""Synthetic-only evaluation controls; never reads or scores the real cohort."""

from __future__ import annotations

import csv
import hashlib
import json

import numpy as np
import pytest
import torch
from moe_unet_research import data, evaluation, metrics
from PIL import Image
from torch import nn
from torch.nn import functional as F

AUTHORIZATION = {"test_started": True, "selection_sha256": "ab" * 32}


@pytest.fixture(autouse=True)
def single_thread():
    previous = torch.get_num_threads()
    torch.set_num_threads(1)
    yield
    torch.set_num_threads(previous)


@pytest.fixture
def manifest(tmp_path):
    root = tmp_path / "synthetic"
    root.mkdir()
    rows = []
    for split in ("val", "test"):
        # Intentionally nonlexical ID order, heterogeneous original sizes, odd N.
        for index, suffix in enumerate(("9", "2", "7")):
            identifier = f"{split}_{suffix}"
            target = np.zeros((5, 7) if index == 0 else (4, 4), dtype=np.uint8)
            if index == 0:
                target[1:4, 2:5] = 1
            elif index == 1:
                target[:] = 1
            else:
                target[0, 0] = target[1, 1] = 1
                target[2:4, 2:4] = 1
            image = np.full(target.shape, (0, 127, 255)[index], dtype=np.uint8)
            if split == "val":
                image[0, 0] = (int(image[0, 0]) + 1) % 256  # No cross-split duplicates.
            image_name, mask_name = f"{identifier}.png", f"{identifier}_mask.png"
            Image.fromarray(image).save(root / image_name)
            Image.fromarray(target).save(root / mask_name)
            height, width = target.shape
            rows.append(
                {
                    "id": identifier,
                    "case": f"case_{identifier}",
                    "pathology": "synthetic",
                    "split": split,
                    "image": image_name,
                    "mask": mask_name,
                    "image_sha256": hashlib.sha256(
                        (root / image_name).read_bytes()
                    ).hexdigest(),
                    "mask_sha256": hashlib.sha256(
                        (root / mask_name).read_bytes()
                    ).hexdigest(),
                    "width": width,
                    "height": height,
                    "csv_width": width,
                    "csv_height": height,
                    "metadata_dimension_override": False,
                }
            )
    result = {
        "schema_version": 1,
        "source": "synthetic-only",
        "dataset_root": str(root),
        "split_seed": 42,
        "split_unit": "Case",
        "patient_identity_independently_verified": False,
        "rows": rows,
        "split_counts": {"train": 0, "val": 3, "test": 3},
    }
    path = tmp_path / "fixture_manifest.json"
    path.write_text(json.dumps(result))
    return data.load_manifest(path)  # Real schema, hashes and decoded geometry.


class SyntheticModel(nn.Module):
    def __init__(self, experts=False, fail_second=False):
        super().__init__()
        self.bias = nn.Parameter(torch.zeros(()))
        self.bn = nn.BatchNorm2d(1)
        self.experts = experts
        self.fail_second = fail_second
        self.batch_sizes = []
        self.encode_calls = 0
        self.decode_calls = 0
        self.observed_modes = []

    def encode(self, inputs):
        self.encode_calls += 1
        self.observed_modes.append(
            (self.training, self.bn.training, torch.is_inference_mode_enabled())
        )
        self.bn(inputs)
        base = inputs.mean((1, 2, 3)) + 2
        bottleneck = base[:, None, None, None].expand(-1, 2, 2, 2)
        return bottleneck, (inputs,)

    def decode(self, features, skips):
        self.decode_calls += 1
        assert skips[0].shape[-2:] == (256, 256)
        assert not self.training and torch.is_inference_mode_enabled()
        return F.interpolate(features[:, :1], size=(256, 256), mode="nearest")

    def forward_details(self, inputs):
        self.batch_sizes.append(len(inputs))
        if self.fail_second and len(self.batch_sizes) == 2:
            raise RuntimeError("synthetic second-batch failure")
        assert inputs.shape[1:] == (1, 256, 256)
        base, _ = self.encode(inputs)
        intensity = inputs.mean((1, 2, 3))
        logits = torch.zeros_like(inputs) + self.bias * 0
        logits[intensity < -0.5] = -20
        pattern = torch.full((1, 1, 4, 4), -20.0, device=inputs.device)
        pattern[0, 0, 0, 0] = pattern[0, 0, 1, 1] = 20
        pattern[0, 0, 2:4, 2:4] = 20
        logits[intensity > 0.5] = F.interpolate(pattern, (256, 256), mode="nearest")
        ratio = (intensity + 1) / 2
        weights = torch.stack((ratio / 2, (1 - ratio) / 2, ratio * 0 + 0.5), dim=1)
        features = torch.stack((base, -base, 2 * base), dim=1)
        return {
            "logits": logits,
            "router_weights": weights if self.experts else None,
            "expert_features": features if self.experts else None,
        }


def csv_rows(output, variant="raw"):
    with (output / f"{variant}.csv").open(newline="") as stream:
        return list(csv.DictReader(stream))


@pytest.mark.parametrize(
    "authorization",
    [
        None,
        {},
        {"test_started": False, "selection_sha256": "a" * 64},
        {"test_started": 1, "selection_sha256": "a" * 64},
        {"test_started": True},
        {"test_started": True, "selection_sha256": "x" * 64},
        {"test_started": True, "selection_sha256": "a" * 63},
        {"test_started": True, "selection_sha256": 64},
    ],
)
def test_test_gate_precedes_all_dataset_and_model_access(
    tmp_path, monkeypatch, authorization
):
    def forbidden(*args, **kwargs):
        pytest.fail("Dataset must not be constructed before authorization")

    monkeypatch.setattr(data, "SegmentationDataset", forbidden)
    with pytest.raises(ValueError, match="authorization"):
        evaluation.evaluate_one(
            None, None, {}, "test", tmp_path / "out", [16], authorization=authorization
        )
    assert not (tmp_path / "out").exists()


def test_train_scoring_is_unsupported(tmp_path):
    with pytest.raises(ValueError, match="not train"):
        evaluation.evaluate_one(None, None, {}, "train", tmp_path / "out", [1])


@pytest.mark.parametrize(
    "config,thresholds,split,match",
    [
        ({"probability_threshold": 0.4}, [1], "val", "0.5"),
        ({"input_size": 16}, [1], "val", "input_size"),
        ({"batch_size": 1}, [1], "val", "batch_size"),
        ({}, [], "val", "positive integers"),
        ({}, [0], "val", "positive integers"),
        ({}, [True], "val", "positive integers"),
        ({}, [1.5], "val", "positive integers"),
        ({}, [1, 1], "val", "Duplicate"),
        ({}, [1, 16], "test", "exactly one"),
    ],
)
def test_protocol_inputs_rejected_before_scoring(
    tmp_path, config, thresholds, split, match
):
    with pytest.raises(ValueError, match=match):
        evaluation.evaluate_one(
            None,
            None,
            config,
            split,
            tmp_path / "out",
            thresholds,
            authorization=AUTHORIZATION,
        )
    assert not (tmp_path / "out").exists()


def test_val_variants_use_original_geometry_four_connectivity_and_macro_dice(
    manifest, tmp_path, monkeypatch
):
    def forbidden(*args, **kwargs):
        pytest.fail("Validation must not pay for HD95")

    monkeypatch.setattr(metrics, "hd95", forbidden)
    output = tmp_path / "val_output"
    model = SyntheticModel()
    result = evaluation.evaluate_one(manifest, model, {}, "val", output, [16, 1, 2])
    assert model.batch_sizes == [2, 1]
    assert result["split"] == "val" and result["image_count"] == 3
    assert result["output"] == str(output)
    assert result["routing"] is None and result["stratified"] == {}
    assert list(result["variants"]) == ["raw", "bfs_16", "bfs_1", "bfs_2"]
    assert result["variants"]["raw"]["macro_dice"] == pytest.approx(2 / 3)
    assert result["variants"]["raw"]["prediction_empty_failure_count"] == 1
    assert result["variants"]["raw"]["zero_overlap_count"] == 1
    assert result["variants"]["raw"]["hd95_missing_count"] == 3
    assert result["variants"]["raw"]["empty_gt_false_positive_rate"] is None
    raw_rows = csv_rows(output)
    assert [row["id"] for row in raw_rows] == ["val_9", "val_2", "val_7"]
    assert [row["case"] for row in raw_rows] == [
        "case_val_9",
        "case_val_2",
        "case_val_7",
    ]
    assert "hd95_px" not in raw_rows[0]
    assert raw_rows[0]["weight_0"] == raw_rows[0]["expert_cosine_0_1"] == ""
    assert float(raw_rows[0]["gt_area_fraction"]) == pytest.approx(9 / 35)
    assert float(raw_rows[0]["compactness"]) == pytest.approx(4 / np.pi)
    assert int(raw_rows[0]["image_pixels"]) == 35
    assert raw_rows == csv_rows(output, "bfs_1")
    # Diagonal singletons are separate components, not one 8-connected region.
    assert int(raw_rows[2]["predicted_pixels"]) == 6
    assert int(csv_rows(output, "bfs_2")[2]["predicted_pixels"]) == 4
    assert int(csv_rows(output, "bfs_16")[2]["predicted_pixels"]) == 0
    assert not (output / "artifacts").exists()
    assert json.loads((output / "summary.json").read_text()) == result
    assert result["evaluation_wall_seconds"] > 0
    assert "training_seconds" not in result


def test_test_all_images_artifacts_hd95_failures_and_predeclared_strata(
    manifest, tmp_path
):
    output = tmp_path / "test_output"
    cutoffs = {
        "area_fraction_q25": 9 / 35,
        "area_fraction_q75": 6 / 16,
        "compactness_q75": 4 / np.pi,
    }
    result = evaluation.evaluate_one(
        manifest,
        SyntheticModel(),
        {},
        "test",
        output,
        [16],
        strata=cutoffs,
        authorization=AUTHORIZATION,
    )
    raw_rows = csv_rows(output)
    assert [row["size_group"] for row in raw_rows] == ["small", "large", "middle"]
    assert [row["boundary_group"] for row in raw_rows] == ["complex"] * 3
    assert raw_rows[0]["hd95_status"] == "one_empty"
    assert raw_rows[0]["hd95_px"] == ""
    for variant in ("raw", "bfs_16"):
        aggregate = result["variants"][variant]
        assert aggregate["one_empty_count"] == (1 if variant == "raw" else 2)
        assert aggregate["hd95_finite_count"] == (2 if variant == "raw" else 1)
        assert aggregate["hd95_missing_count"] == 0
        assert aggregate["macro_hd95_px"] == 0
        assert aggregate["empty_gt_count"] == 0
        assert aggregate["empty_gt_false_positive_rate"] is None
        groups = result["stratified"][variant]
        assert sum(g["image_count"] for g in groups["size"].values()) == 3
        assert groups["boundary"]["ordinary"]["image_count"] == 0
        assert groups["boundary"]["ordinary"]["macro_dice"] is None
    files = sorted((output / "artifacts").glob("*.npz"))
    assert {path.stem for path in files} == {"test_9", "test_2", "test_7"}
    dataset = data.SegmentationDataset(manifest, "test")
    for path in files:
        with np.load(path, allow_pickle=False) as artifact:
            _, target = dataset.original_pair(path.stem)
            assert set(artifact.files) == {
                "probability_raw",
                "target",
                "prediction_raw",
                "prediction_bfs_16",
            }
            for key in artifact.files:
                assert artifact[key].shape == target.shape
                assert artifact[key].dtype == (
                    np.float32 if key == "probability_raw" else np.uint8
                )
            np.testing.assert_array_equal(artifact["target"], target)
            np.testing.assert_array_equal(
                artifact["prediction_raw"], artifact["probability_raw"] >= 0.5
            )
            np.testing.assert_array_equal(
                artifact["prediction_bfs_16"],
                metrics.remove_small_components(artifact["prediction_raw"], 16),
            )
    # Zero logits remain exactly 0.5 float32, inclusive threshold gives foreground.
    with np.load(output / "artifacts" / "test_2.npz") as artifact:
        assert np.all(artifact["probability_raw"] == np.float32(0.5))
        assert np.all(artifact["prediction_raw"] == 1)


@pytest.mark.parametrize("save_experts", [True, False])
def test_expert_diagnostics_artifacts_and_no_parameter_or_bn_updates(
    manifest, tmp_path, save_experts
):
    output = tmp_path / "expert_output"
    model = SyntheticModel(experts=True)
    model.train()
    model.bn.eval()  # Even heterogeneous original module modes must be restored.
    modes = [module.training for module in model.modules()]
    before = {key: value.clone() for key, value in model.state_dict().items()}
    config = {} if save_experts else {"save_expert_outputs": False}
    result = evaluation.evaluate_one(
        manifest, model, config, "test", output, [1], authorization=AUTHORIZATION
    )
    assert model.batch_sizes == [2, 1]
    assert all(mode == (False, False, True) for mode in model.observed_modes)
    assert [module.training for module in model.modules()] == modes
    for key, value in model.state_dict().items():
        assert torch.equal(value, before[key])
    assert all(parameter.grad is None for parameter in model.parameters())
    assert model.encode_calls == (4 if save_experts else 2)
    assert model.decode_calls == (6 if save_experts else 0)
    rows = csv_rows(output)
    weights = np.array([[float(row[f"weight_{i}"]) for i in range(3)] for row in rows])
    assert result["routing"] == metrics.routing_summary(weights)
    np.testing.assert_allclose(weights[[0, 2]], [[0, 0.5, 0.5], [0.5, 0, 0.5]])
    for row in rows:
        assert float(row["routing_entropy"]) > 0
        assert float(row["expert_cosine_0_1"]) == pytest.approx(-1)
        assert float(row["expert_cosine_0_2"]) == pytest.approx(1)
        assert float(row["expert_cosine_1_2"]) == pytest.approx(-1)
    assert rows == csv_rows(output, "bfs_1")
    for identifier, base in (("test_9", 1), ("test_2", 2 - 1 / 255), ("test_7", 3)):
        with np.load(output / "artifacts" / f"{identifier}.npz") as artifact:
            if save_experts:
                features = artifact["expert_features"]
                assert features.shape == (3, 2, 2, 2)
                assert features.dtype == np.float32
                np.testing.assert_allclose(
                    features[:, 0, 0, 0], [base, -base, base * 2]
                )
                probabilities = artifact["expert_probabilities"]
                assert probabilities.shape == (3, *artifact["target"].shape)
                assert probabilities.dtype == np.float32
                expected = torch.tensor([base, -base, 2 * base]).sigmoid().numpy()
                np.testing.assert_allclose(probabilities[:, 0, 0], expected, rtol=1e-6)
            else:
                assert "expert_features" not in artifact
                assert "expert_probabilities" not in artifact
    if save_experts:
        assert "not independently trained" in result["expert_output_interpretation"]
    else:
        assert result["expert_output_interpretation"] is None


def test_existing_output_is_never_touched(manifest, tmp_path):
    output = tmp_path / "existing"
    output.mkdir()
    sentinel = output / "summary.json"
    sentinel.write_text("preserve bytes")
    model = SyntheticModel()
    with pytest.raises(FileExistsError):
        evaluation.evaluate_one(manifest, model, {}, "val", output, [1])
    assert sentinel.read_text() == "preserve bytes"
    assert list(output.iterdir()) == [sentinel]
    assert model.batch_sizes == []


def test_failed_batch_preserves_completed_images_and_diagnostics(manifest, tmp_path):
    output = tmp_path / "failed"
    model = SyntheticModel(fail_second=True)
    model.train()
    before = {key: value.clone() for key, value in model.state_dict().items()}
    with pytest.raises(RuntimeError, match="second-batch failure"):
        evaluation.evaluate_one(
            manifest, model, {}, "test", output, [1], authorization=AUTHORIZATION
        )
    assert model.training and model.bn.training
    for key, value in model.state_dict().items():
        assert torch.equal(value, before[key])
    assert len(csv_rows(output)) == len(csv_rows(output, "bfs_1")) == 2
    assert len(list((output / "artifacts").glob("*.npz"))) == 2
    failure = json.loads((output / "failure.json").read_text())
    assert failure["exception_type"] == "RuntimeError"
    assert failure["message"] == "synthetic second-batch failure"
    assert failure["evaluation_wall_seconds"] > 0
    assert not (output / "summary.json").exists()
    with pytest.raises(FileExistsError):
        evaluation.evaluate_one(manifest, model, {}, "val", output, [1])


@pytest.mark.parametrize("field", ["logits", "router_weights", "expert_features"])
def test_nonfinite_model_outputs_fail_loudly(manifest, tmp_path, field):
    class Nonfinite(SyntheticModel):
        def forward_details(self, inputs):
            detail = super().forward_details(inputs)
            detail[field].flatten()[0] = float("nan")
            return detail

    output = tmp_path / "nonfinite"
    with pytest.raises((ValueError, FloatingPointError), match="finite"):
        evaluation.evaluate_one(
            manifest, Nonfinite(experts=True), {}, "val", output, [1]
        )
    assert (output / "failure.json").is_file()
    assert not (output / "summary.json").exists()


def test_features_require_encode_decode_without_silently_dropping_artifacts(
    manifest, tmp_path
):
    class MissingDecoder(SyntheticModel):
        decode = None

    output = tmp_path / "missing_decoder"
    with pytest.raises(ValueError, match="encode and model.decode"):
        evaluation.evaluate_one(
            manifest,
            MissingDecoder(experts=True),
            {},
            "test",
            output,
            [1],
            authorization=AUTHORIZATION,
        )
    assert (output / "failure.json").is_file()


@pytest.mark.parametrize(
    "strata",
    [
        {},
        {"area_fraction_q25": 0.5, "area_fraction_q75": 0.2, "compactness_q75": 2},
        {
            "area_fraction_q25": 0.2,
            "area_fraction_q75": 0.5,
            "compactness_q75": float("nan"),
        },
    ],
)
def test_invalid_strata_are_not_recomputed_from_test(tmp_path, strata):
    with pytest.raises(ValueError, match="cutoffs"):
        evaluation.evaluate_one(
            None,
            None,
            {},
            "test",
            tmp_path / "out",
            [1],
            strata=strata,
            authorization=AUTHORIZATION,
        )
    assert not (tmp_path / "out").exists()
