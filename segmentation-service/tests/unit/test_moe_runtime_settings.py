from __future__ import annotations

import pytest

from app.core.config.settings import Settings, effective_model_settings
from app.core.errors.exceptions import InferenceUnavailableError
from app.inference.moe_bundle import moe_manifest, require_mps_device


@pytest.fixture
def manifest_reader(monkeypatch):
    monkeypatch.setattr(
        "app.inference.model_bundle.read_bundle_manifest", lambda _: moe_manifest("best.pt")
    )
    monkeypatch.setattr("app.inference.model_bundle.file_sha256", lambda _: "a" * 64)


def test_moe_effective_settings_are_fixed_and_idempotent(manifest_reader):
    original = Settings(model_manifest_path="test-only/manifest.json", device="mps")
    effective = effective_model_settings(original)
    assert effective.min_region_pixels == 64
    assert effective.device == "mps"
    assert effective.pixel_spacing_mm is None
    assert effective.allow_random_weights is False
    assert effective.model_name == "moe-unet-E3-seed42-research"
    assert effective_model_settings(effective) is effective
    assert original.min_region_pixels == 24


@pytest.mark.parametrize(
    "field,value",
    [("device", "cpu"), ("min_region_pixels", 16), ("min_region_pixels", 256),
     ("probability_threshold", 0.6), ("input_height", 512), ("in_channels", 2),
     ("allow_random_weights", True), ("pixel_spacing_mm", 0.7)],
)
def test_moe_conflicting_settings_are_not_silently_overridden(manifest_reader, field, value):
    settings = {"model_manifest_path": "test-only/manifest.json", "device": "mps", field: value}
    with pytest.raises(InferenceUnavailableError, match="Conflicting frozen E3"):
        effective_model_settings(Settings(**settings))


def test_moe_requires_available_actual_mps(monkeypatch):
    torch = pytest.importorskip("torch")
    monkeypatch.delenv("PYTORCH_ENABLE_MPS_FALLBACK", raising=False)
    monkeypatch.setattr(torch.backends.mps, "is_available", lambda: False)
    with pytest.raises(ValueError, match="MPS"):
        require_mps_device("mps")
    monkeypatch.setattr(torch.backends.mps, "is_available", lambda: True)
    with pytest.raises(ValueError, match="MPS"):
        require_mps_device("cpu")
    for value in ["1", "true", "01", " 1", "1 "]:
        monkeypatch.setenv("PYTORCH_ENABLE_MPS_FALLBACK", value)
        with pytest.raises(ValueError, match="MPS"):
            require_mps_device("mps")
