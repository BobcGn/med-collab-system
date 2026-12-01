"""CPU-only synthetic architecture regressions; no datasets or training runs."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
import torch
from moe_unet_research.models import build_model
from moe_unet_research.models.experts import ResidualBottleneck
from torch import nn


@pytest.fixture(autouse=True)
def _cpu_threads():
    previous = torch.get_num_threads()
    torch.set_num_threads(2)
    yield
    torch.set_num_threads(previous)


def _small(experiment: str):
    return build_model(experiment, base_channels=2, expert_width=4, router_hidden=4)


def _parameters(model):
    return sum(parameter.numel() for parameter in model.parameters())


@pytest.mark.parametrize("experiment", ["E0", "E1", "E2", "E3"])
@pytest.mark.parametrize("shape", [(32, 32), (33, 47), (17, 19)])
def test_shapes_all(experiment, shape):
    torch.manual_seed(42)
    model = _small(experiment).eval()
    value = torch.randn(2, 1, *shape)
    with torch.no_grad():
        logits = model(value)
        details = model.forward_details(value)
    assert isinstance(logits, torch.Tensor)
    assert logits.shape == (2, 1, *shape)
    assert torch.isfinite(logits).all()
    assert set(details) == {"logits", "router_weights", "expert_features"}
    torch.testing.assert_close(logits, details["logits"], rtol=0, atol=0)
    if experiment in ("E0", "E1"):
        assert details["router_weights"] is None
        assert details["expert_features"] is None
    else:
        weights = details["router_weights"]
        features = details["expert_features"]
        assert weights.shape == (2, 3)
        assert features.shape == (2, 3, 32, shape[0] // 16, shape[1] // 16)
        assert torch.isfinite(features).all()
        assert (weights >= 0).all()
        torch.testing.assert_close(weights.sum(dim=1), torch.ones(2))


@pytest.mark.parametrize("experiment", ["E2", "E3"])
def test_every_expert_receives_finite_nonzero_gradients(experiment):
    torch.manual_seed(42)
    model = _small(experiment)
    value = torch.randn(2, 1, 33, 47)
    target = torch.rand_like(value)
    nn.functional.binary_cross_entropy_with_logits(model(value), target).backward()
    for expert in model.experts:
        for name, parameter in expert.named_parameters():
            assert parameter.grad is not None, name
            assert torch.isfinite(parameter.grad).all(), name
            assert parameter.grad.abs().sum() > 0, name


def test_router_gradient_learnability():
    torch.manual_seed(42)
    model = _small("E3")
    value = torch.randn(2, 1, 33, 47)
    target = torch.rand_like(value)
    details = model.forward_details(value)
    torch.testing.assert_close(details["router_weights"], torch.full((2, 3), 1 / 3))
    nn.functional.binary_cross_entropy_with_logits(details["logits"], target).backward()
    first, last = model.router.mlp[0], model.router.mlp[2]
    for parameter in (last.weight, last.bias):
        assert torch.isfinite(parameter.grad).all()
        assert parameter.grad.abs().sum() > 0
    for parameter in (first.weight, first.bias):
        assert parameter.grad is not None
        assert torch.count_nonzero(parameter.grad) == 0
    # A nonzero final layer opens the gradient path into the first layer.
    # This is a synthetic gradient probe, not a training/optimizer run.
    with torch.no_grad():
        last.weight.add_(torch.randn_like(last.weight) * 0.1)
    model.zero_grad(set_to_none=True)
    nn.functional.binary_cross_entropy_with_logits(model(value), target).backward()
    for parameter in model.router.parameters():
        assert torch.isfinite(parameter.grad).all()
        assert parameter.grad.abs().sum() > 0


def test_uniform_initial_routing_matches_fixed_average():
    torch.manual_seed(42)
    fixed = _small("E2").eval()
    torch.manual_seed(42)
    routed = _small("E3").eval()
    value = torch.randn(2, 1, 33, 47)
    with torch.no_grad():
        fixed_details = fixed.forward_details(value)
        routed_details = routed.forward_details(value)
    for key in fixed_details:
        torch.testing.assert_close(
            fixed_details[key], routed_details[key], rtol=0, atol=0
        )
    assert torch.count_nonzero(routed.router.mlp[-1].weight) == 0
    assert torch.count_nonzero(routed.router.mlp[-1].bias) == 0


@pytest.mark.parametrize("base,width,hidden", [(2, 4, 4), (32, 64, 32)])
def test_parameter_matching_and_router_overhead(base, width, hidden):
    counts = {
        experiment: _parameters(build_model(experiment, base, width, hidden))
        for experiment in ("E0", "E1", "E2", "E3")
    }
    channels = base * 16
    # Bias-free convolutions plus two affine BN parameters per channel.
    block_count = 2 * channels * width + 9 * width**2 + 4 * width + 2 * channels
    router_count = channels * hidden + hidden + hidden * 3 + 3
    assert counts["E1"] == counts["E2"] == counts["E0"] + 3 * block_count
    assert counts["E3"] == counts["E2"] + router_count
    if base == 32:
        assert router_count / counts["E2"] < 0.01


def test_common_initialization_parity():
    torch.manual_seed(42)
    baseline = _small("E0").state_dict()
    for experiment in ("E1", "E2", "E3"):
        torch.manual_seed(42)
        state = _small(experiment).state_dict()
        for key, value in baseline.items():
            torch.testing.assert_close(state[key], value, rtol=0, atol=0)
    torch.manual_seed(42)
    serial = _small("E1")
    torch.manual_seed(42)
    parallel = _small("E2")
    torch.manual_seed(42)
    routed = _small("E3")
    for block, expert in zip(serial.blocks, parallel.experts, strict=True):
        for key, value in block.state_dict().items():
            torch.testing.assert_close(expert.state_dict()[key], value, rtol=0, atol=0)
    for key, value in parallel.state_dict().items():
        torch.testing.assert_close(routed.state_dict()[key], value, rtol=0, atol=0)


def test_serial_and_parallel_connections():
    value = torch.randn(2, 1, 33, 47)
    for experiment in ("E1", "E2", "E3"):
        model = _small(experiment).eval()
        with torch.no_grad():
            features, skips = model.encode(value)
            if experiment == "E1":
                for block in model.blocks:
                    assert block.block[3].dilation == (1, 1)
                    features = block(features)
                expected = model.decode(features, skips)
            else:
                for expert, dilation in zip(model.experts, (1, 2, 3), strict=True):
                    assert expert.block[3].dilation == (dilation, dilation)
                outputs = torch.stack(
                    [expert(features) for expert in model.experts], dim=1
                )
                expected = model.decode(outputs.mean(dim=1), skips)
            torch.testing.assert_close(model(value), expected)


def test_residual_block_is_identity_when_branch_zero():
    block = ResidualBottleneck(32, 4, dilation=3).eval()
    with torch.no_grad():
        block.block[-1].weight.zero_()
        block.block[-1].bias.zero_()
        value = torch.randn(2, 32, 3, 5)
        torch.testing.assert_close(block(value), value, rtol=0, atol=0)


@pytest.mark.parametrize("base", [2, 32])
def test_e0_exact_independent_production_parity(base):
    # Test-only direct import avoids loading the service or its dependencies.
    path = (
        Path(__file__).resolve().parents[3]
        / "segmentation-service/app/inference/engines/unet_model.py"
    )
    spec = importlib.util.spec_from_file_location("production_unet_reference", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    torch.manual_seed(42)
    reference = module.UNet2D(1, 1, base_channels=base).eval()
    torch.manual_seed(42)
    model = build_model("E0", base_channels=base).eval()
    expected_state, actual_state = reference.state_dict(), model.state_dict()
    assert list(actual_state) == list(expected_state)
    for key, expected in expected_state.items():
        torch.testing.assert_close(actual_state[key], expected, rtol=0, atol=0)
    model.load_state_dict(expected_state, strict=True)
    value = torch.randn(2, 1, 33, 47)
    with torch.no_grad():
        torch.testing.assert_close(model(value), reference(value), rtol=0, atol=0)


@pytest.mark.parametrize("experiment", ["E0", "E1", "E2", "E3"])
def test_state_dict_roundtrip(experiment):
    model = _small(experiment).eval()
    restored = _small(experiment).eval()
    restored.load_state_dict(model.state_dict(), strict=True)
    value = torch.randn(2, 1, 33, 47)
    with torch.no_grad():
        torch.testing.assert_close(restored(value), model(value), rtol=0, atol=0)


@pytest.mark.parametrize("experiment", ["e0", "E4", "", None])
def test_unknown_experiment_rejected(experiment):
    with pytest.raises(ValueError, match="Unknown experiment"):
        build_model(experiment)


@pytest.mark.parametrize("name", ["base_channels", "expert_width", "router_hidden"])
@pytest.mark.parametrize("value", [0, -1, 1.5, True])
def test_invalid_dimensions_rejected(name, value):
    with pytest.raises(ValueError, match=name):
        build_model("E3", **{name: value})
