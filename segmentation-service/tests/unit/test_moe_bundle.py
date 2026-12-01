from __future__ import annotations

import copy

import pytest

from app.inference.moe_bundle import (
    CHECKPOINT_SHA256,
    DATA_MANIFEST_SHA256,
    TRAINING_SOURCE_SHA256,
    moe_manifest,
    validate_checkpoint_identity,
    validate_moe_manifest,
    validate_state,
)


def checkpoint_metadata():
    return {
        "schema_version": 1,
        "experiment": "E3",
        "seed": 42,
        "epoch": 29,
        "source_sha256": TRAINING_SOURCE_SHA256,
        "manifest_sha256": DATA_MANIFEST_SHA256,
        "model_state_dict": {},
    }


def test_meta_architecture_preserves_parameter_count_keys_and_rng():
    torch = pytest.importorskip("torch")
    from app.inference.engines.moe_unet_model import MoEUNet

    before = torch.get_rng_state().clone()
    with torch.device("meta"):
        model = MoEUNet()
    assert torch.equal(before, torch.get_rng_state())
    assert sum(p.numel() for p in model.parameters()) == 8_090_020
    state = model.state_dict()
    assert state["router.mlp.0.weight"].shape == (32, 512)
    assert state["router.mlp.2.weight"].shape == (3, 32)
    assert len(model.experts) == 3
    for expert, dilation in zip(model.experts, (1, 2, 3), strict=True):
        assert expert.block[3].dilation == (dilation, dilation)
    assert all(p.is_meta for p in model.parameters())


def test_fixed_manifest_and_original_checkpoint_identity():
    manifest = moe_manifest("best.pt")
    validate_moe_manifest(manifest)
    assert manifest["weights"]["sha256"] == CHECKPOINT_SHA256
    validate_checkpoint_identity(checkpoint_metadata())


@pytest.mark.parametrize(
    "field,value",
    [("seed", 43), ("seed", True), ("epoch", 30), ("experiment", "E2"),
     ("schema_version", True), ("source_sha256", "0" * 64),
     ("manifest_sha256", "0" * 64)],
)
def test_embedded_identity_rejects_drift(field, value):
    checkpoint = checkpoint_metadata()
    checkpoint[field] = value
    with pytest.raises(ValueError):
        validate_checkpoint_identity(checkpoint)


@pytest.mark.parametrize(
    "section,field,value",
    [("model_config", "routed", False), ("model_config", "base_channels", 64),
     ("model_config", "input_width", 512), ("model_config", "expert_dilations", [1, 1, 1]),
     ("model_config", "output_classes", True), ("model_identity", "seed", 44),
     ("execution", "device", "cpu"), ("execution", "dtype", "float16"),
     ("execution", "inference_batch_size", 1), ("execution", "single_image_policy", "none"),
     ("postprocessing", "min_region_pixels", 256), ("postprocessing", "connectivity", 8),
     ("weights", "state_dict_key", "state_dict"), ("weights", "sha256", "0" * 64),
     ("training", "source_sha256", "0" * 64)],
)
def test_fixed_contract_rejects_drift(section, field, value):
    manifest = copy.deepcopy(moe_manifest("best.pt"))
    manifest[section][field] = value
    with pytest.raises(ValueError):
        validate_moe_manifest(manifest)


@pytest.mark.parametrize("threshold", [0.499, 0.501, True])
def test_fixed_probability_threshold(threshold):
    manifest = moe_manifest("best.pt")
    manifest["threshold"] = threshold
    with pytest.raises(ValueError):
        validate_moe_manifest(manifest)


@pytest.mark.parametrize("failure", ["missing", "extra", "shape", "dtype", "nan"])
def test_state_checks_all_keys_shapes_dtypes_and_finiteness(failure):
    torch = pytest.importorskip("torch")
    expected = {"weight": torch.empty(2, device="meta"),
                "num_batches_tracked": torch.empty((), dtype=torch.int64, device="meta")}
    state = {"weight": torch.zeros(2), "num_batches_tracked": torch.tensor(0)}
    validate_state(state, expected)
    if failure == "missing":
        del state["weight"]
    elif failure == "extra":
        state["extra"] = torch.zeros(1)
    elif failure == "shape":
        state["weight"] = torch.zeros(3)
    elif failure == "dtype":
        state["weight"] = torch.zeros(2, dtype=torch.float16)
    else:
        state["weight"][0] = float("nan")
    with pytest.raises(ValueError):
        validate_state(state, expected)


def test_legacy_exporter_must_not_mislabel_moe(tmp_path):
    torch = pytest.importorskip("torch")
    from app.inference.engines.moe_unet_model import MoEUNet
    from app.inference.model_bundle import export_bundle
    with torch.device("meta"):
        model = MoEUNet()
    with pytest.raises(ValueError, match="UNet2D"):
        export_bundle(model, tmp_path / "wrong", model_config={}, training={"test": True})
    assert not (tmp_path / "wrong").exists()
