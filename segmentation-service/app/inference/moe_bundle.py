"""Fixed, fail-closed contract for the approved E3 seed42 research model."""
from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

ARCHITECTURE = "moe_unet_soft_v1"
CHECKPOINT_SHA256 = "e25d0e0ebd3d255dc4f95b4fc74d15ebfe58332fe833a1654f5727992dc3eecd"
TRAINING_SOURCE_SHA256 = "9ab10530d4816d26f25ec3540bd8ae54969163750fc3ae02551cbb78de5482c7"
DATA_MANIFEST_SHA256 = "358a8a8bd19404fa1f4aca24fa9b2e95394a83e5d1cbc3e9306fa8ed503177b0"
MODEL_CONFIG = {
    "in_channels": 1, "output_classes": 1, "base_channels": 32,
    "input_height": 256, "input_width": 256, "expert_width": 64,
    "router_hidden": 32, "expert_dilations": [1, 2, 3], "routed": True,
    "supported_image_types": ["ULTRASOUND"],
}
IDENTITY = {"experiment": "E3", "seed": 42, "epoch": 29,
            "routing_mode": "dynamic_soft", "checkpoint_sha256": CHECKPOINT_SHA256,
            "source_sha256": TRAINING_SOURCE_SHA256,
            "manifest_sha256": DATA_MANIFEST_SHA256}
EXECUTION = {"device": "mps", "dtype": "float32", "inference_batch_size": 2,
             "single_image_policy": "duplicate_single_return_first"}
POSTPROCESSING = {"connectivity": 4, "min_region_pixels": 64, "resolution": "original_image"}


def _exact(actual: Any, expected: Any, name: str) -> None:
    if type(actual) is not type(expected):
        raise ValueError(f"Invalid E3 {name} type")
    if isinstance(expected, dict):
        if actual.keys() != expected.keys():
            raise ValueError(f"Invalid E3 {name} fields")
        for key, value in expected.items():
            _exact(actual[key], value, f"{name}.{key}")
    elif isinstance(expected, list):
        if len(actual) != len(expected):
            raise ValueError(f"Invalid E3 {name} length")
        for index, value in enumerate(expected):
            _exact(actual[index], value, f"{name}.{index}")
    elif actual != expected:
        raise ValueError(f"Conflicting frozen E3 {name}")


def moe_manifest(filename: str) -> dict[str, Any]:
    import copy

    from app.inference.model_bundle import PREPROCESSING

    return copy.deepcopy({
        "schema_version": 1, "architecture": ARCHITECTURE, "intended_use": "research",
        "model_config": MODEL_CONFIG, "model_identity": IDENTITY, "execution": EXECUTION,
        "postprocessing": POSTPROCESSING, "preprocessing": PREPROCESSING, "threshold": 0.5,
        "weights": {"file": filename, "sha256": CHECKPOINT_SHA256,
                    "format": "research_checkpoint_v1", "state_dict_key": "model_state_dict"},
        "training": {"source_sha256": TRAINING_SOURCE_SHA256,
                     "manifest_sha256": DATA_MANIFEST_SHA256, "research_only": True},
    })


def validate_moe_manifest(manifest: dict[str, Any]) -> None:
    expected = moe_manifest(manifest.get("weights", {}).get("file", ""))
    for key in ("schema_version", "architecture", "intended_use", "model_config",
                "model_identity", "execution", "postprocessing", "preprocessing",
                "threshold", "weights", "training"):
        _exact(manifest.get(key), expected[key], key)


def validate_checkpoint_identity(checkpoint: Any) -> None:
    if not isinstance(checkpoint, dict):
        raise ValueError("E3 checkpoint must be a metadata mapping")
    expected = {"schema_version": 1, "experiment": "E3", "seed": 42, "epoch": 29,
                "source_sha256": TRAINING_SOURCE_SHA256,
                "manifest_sha256": DATA_MANIFEST_SHA256}
    if set(checkpoint) != set(expected) | {"model_state_dict"}:
        raise ValueError("E3 checkpoint fields do not match best checkpoint")
    for key, value in expected.items():
        _exact(checkpoint.get(key), value, f"checkpoint.{key}")
    if not isinstance(checkpoint["model_state_dict"], Mapping):
        raise ValueError("E3 model_state_dict must be a mapping")


def validate_state(state: Any, expected: Mapping) -> None:
    import torch

    if not isinstance(state, Mapping) or set(state) != set(expected):
        raise ValueError("E3 state keys must match exactly")
    for key, reference in expected.items():
        value = state[key]
        if (not isinstance(value, torch.Tensor) or value.is_meta
                or value.shape != reference.shape or value.dtype != reference.dtype):
            raise ValueError(f"E3 state shape/dtype mismatch: {key}")
        if not torch.isfinite(value).all().item():
            raise ValueError(f"Non-finite E3 tensor: {key}")


def require_mps_device(device: str) -> None:
    import torch

    if (device != "mps" or not torch.backends.mps.is_available()
            or os.getenv("PYTORCH_ENABLE_MPS_FALLBACK") not in (None, "", "0")):
        raise ValueError("Frozen E3 requires available MPS without CPU fallback")


def load_moe_checkpoint(path: Path, device: str):
    import torch

    from app.inference.engines.moe_unet_model import MoEUNet
    from app.inference.model_bundle import file_sha256

    require_mps_device(device)
    if file_sha256(path) != CHECKPOINT_SHA256:
        raise ValueError("Frozen E3 checkpoint checksum mismatch")
    checkpoint = torch.load(path, map_location="cpu", weights_only=True)
    if file_sha256(path) != CHECKPOINT_SHA256:
        raise ValueError("E3 checkpoint changed while loading")
    validate_checkpoint_identity(checkpoint)
    before_rng = torch.get_rng_state().clone()
    with torch.device("meta"):
        model = MoEUNet()
    if not torch.equal(before_rng, torch.get_rng_state()):
        raise ValueError("E3 meta construction changed CPU RNG")
    state = checkpoint["model_state_dict"]
    validate_state(state, model.state_dict())
    result = model.load_state_dict(state, strict=True, assign=True)
    if result.missing_keys or result.unexpected_keys:
        raise ValueError("E3 strict assignment did not match all state")
    model.requires_grad_(False)
    model.eval()
    model.to(device)
    if any(value.is_meta for value in model.state_dict().values()):
        raise ValueError("E3 contains unassigned meta state")
    return model
