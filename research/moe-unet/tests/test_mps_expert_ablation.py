"""Hardware-only synthetic probe; never accesses the BUS-BRA test cohort."""

import pytest
import torch
from moe_unet_research.models import build_model


@pytest.mark.skipif(
    not torch.backends.mps.is_available(), reason="MPS hardware required"
)
@pytest.mark.parametrize("experiment", ["E2", "E3"])
def test_default_mps_expert_shared_decoder_shapes_and_modes(experiment):
    torch.manual_seed(42)
    torch.set_num_threads(2)
    model = build_model(experiment).to("mps").eval()
    before = {name: value.clone() for name, value in model.named_buffers()}
    with torch.inference_mode():
        value = torch.zeros(2, 1, 256, 256, device="mps")
        detail = model.forward_details(value)
        features = detail["expert_features"]
        _, skips = model.encode(value)
        mixed = (features * detail["router_weights"][:, :, None, None, None]).sum(1)
        assert torch.allclose(model.decode(mixed, skips), detail["logits"], atol=1e-6)
        for expert in range(3):
            output = model.decode(features[:, expert], skips)
            assert output.shape == (2, 1, 256, 256)
            assert torch.isfinite(output).all().item()
        assert all(
            torch.equal(before[name], value) for name, value in model.named_buffers()
        )
    del model
    torch.mps.empty_cache()
