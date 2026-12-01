"""Exact baseline arithmetic and finite-gradient regressions, without training."""

import pytest
import torch
from moe_unet_research.losses import BCEDiceLoss, soft_dice_loss
from torch.nn import functional as F


def baseline_dice(logits, target):
    probabilities = logits.sigmoid()
    intersection = (probabilities * target).sum((1, 2, 3))
    denominator = probabilities.sum((1, 2, 3)) + target.sum((1, 2, 3))
    return (1 - (2 * intersection + 1) / (denominator + 1)).mean()


def test_exact_fp32_baseline_value_and_gradient():
    logits = torch.tensor(
        [[[[-4.0, 0.5], [2.0, 8.0]]], [[[0.0, -2.0], [1.0, -0.5]]]], requires_grad=True
    )
    target = torch.tensor([[[[1.0, 0.0], [1.0, 0.0]]], [[[0.0, 0.0], [0.0, 0.0]]]])
    actual = BCEDiceLoss()(logits, target)
    expected = F.binary_cross_entropy_with_logits(logits, target) + baseline_dice(
        logits, target
    )
    torch.testing.assert_close(actual, expected, rtol=0, atol=0)
    (actual_gradient,) = torch.autograd.grad(actual, logits, retain_graph=True)
    (expected_gradient,) = torch.autograd.grad(expected, logits)
    torch.testing.assert_close(actual_gradient, expected_gradient, rtol=0, atol=0)
    assert torch.isfinite(actual_gradient).all()


def test_dice_is_image_macro_not_batch_micro():
    logits = torch.zeros((2, 1, 1, 4))
    target = torch.tensor([[[[0.0, 0.0, 0.0, 0.0]]], [[[1.0, 1.0, 1.0, 1.0]]]])
    expected = ((1 - 1 / 3) + (1 - 5 / 7)) / 2
    assert soft_dice_loss(logits, target).item() == pytest.approx(expected)
    micro = 1 - 5 / 9
    assert soft_dice_loss(logits, target).item() != pytest.approx(micro)


@pytest.mark.parametrize("foreground", [0.0, 1.0])
@pytest.mark.parametrize("magnitude", [-1000.0, 1000.0])
def test_extreme_logits_empty_and_full_gradients(foreground, magnitude):
    logits = torch.full((2, 1, 3, 4), magnitude, requires_grad=True)
    loss = BCEDiceLoss()(logits, torch.full_like(logits, foreground))
    assert torch.isfinite(loss)
    loss.backward()
    assert torch.isfinite(logits.grad).all()


def test_half_precision_inputs_reduce_in_fp32():
    logits = torch.zeros((1, 1, 256, 256), dtype=torch.float16, requires_grad=True)
    loss = BCEDiceLoss()(logits, torch.ones_like(logits))
    assert loss.dtype == torch.float32
    assert torch.isfinite(loss)
    loss.backward()
    assert torch.isfinite(logits.grad).all()


@pytest.mark.parametrize(
    "shape,target_shape",
    [
        ((2, 1, 4, 4), (1, 1, 4, 4)),
        ((2, 2, 4, 4), (2, 2, 4, 4)),
        ((2, 4, 4), (2, 4, 4)),
        ((0, 1, 4, 4), (0, 1, 4, 4)),
        ((1, 1, 0, 4), (1, 1, 0, 4)),
    ],
)
def test_shape_validation(shape, target_shape):
    for function in (soft_dice_loss, BCEDiceLoss()):
        with pytest.raises(ValueError, match="N1HW"):
            function(torch.zeros(shape), torch.zeros(target_shape))


@pytest.mark.parametrize("smooth", [0, -1, float("nan"), float("inf")])
def test_invalid_smoothing(smooth):
    with pytest.raises(ValueError, match="smoothing"):
        soft_dice_loss(
            torch.zeros((1, 1, 2, 2)), torch.zeros((1, 1, 2, 2)), smooth=smooth
        )
