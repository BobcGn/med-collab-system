from types import SimpleNamespace

import numpy as np
import pytest

from app.inference.moe_bundle import moe_manifest


def test_manifest_records_approved_duplicate_single_batch_policy():
    execution = moe_manifest("best.pt")["execution"]
    assert execution["inference_batch_size"] == 2
    assert execution["single_image_policy"] == "duplicate_single_return_first"


def test_single_upload_is_duplicated_but_returns_only_first_probability():
    torch = pytest.importorskip("torch")
    from app.inference.engines.torch_unet_engine import TorchUNetEngine

    class SyntheticLogits(torch.nn.Module):
        def forward(self, tensor):
            self.seen = tensor.detach().clone()
            values = torch.tensor([3.0, -3.0])[:len(tensor)]
            return values[:, None, None, None].expand(-1, 1, 8, 8)

    engine = TorchUNetEngine.__new__(TorchUNetEngine)
    engine.torch = torch
    engine.device = torch.device("cpu")  # Synthetic policy fixture, not a frozen-model fallback.
    engine.model = SyntheticLogits()
    engine.settings = SimpleNamespace(
        bundle_manifest=moe_manifest("best.pt"), in_channels=1, input_height=8, input_width=8,
        output_classes=1, min_region_pixels=64,
    )
    prepared = SimpleNamespace(
        tensor=np.arange(64, dtype=np.float32).reshape(1, 8, 8),
        request=SimpleNamespace(image_type="ULTRASOUND"),
    )
    result = engine.predict(prepared)
    assert engine.model.seen.shape == (2, 1, 8, 8)
    torch.testing.assert_close(engine.model.seen[0], engine.model.seen[1], rtol=0, atol=0)
    np.testing.assert_array_equal(engine.model.seen[0].numpy(), prepared.tensor)
    assert result.probability_map.shape == (8, 8)
    np.testing.assert_allclose(result.probability_map, torch.sigmoid(torch.tensor(3.0)).item())
