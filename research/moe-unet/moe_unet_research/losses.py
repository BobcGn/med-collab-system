"""Standalone FP32 BCE + per-image soft Dice, matching the baseline objective."""

from __future__ import annotations

from math import isfinite

import torch
from torch import Tensor, nn

__all__ = ["soft_dice_loss", "BCEDiceLoss"]


def _validate_shapes(logits: Tensor, target: Tensor) -> None:
    if (
        logits.shape != target.shape
        or logits.ndim != 4
        or logits.shape[1] != 1
        or any(size == 0 for size in logits.shape)
    ):
        raise ValueError(
            "Binary logits and targets must have the same nonempty N1HW shape"
        )


def soft_dice_loss(logits: Tensor, target: Tensor, smooth: float = 1.0) -> Tensor:
    """Mean per-image Dice loss with smooth=1, including empty-GT images.

    FP32 arithmetic avoids half-precision reduction overflow; casts preserve
    gradients to logits. Targets are binary masks (or soft labels in [0,1]).
    """
    _validate_shapes(logits, target)
    if not isfinite(smooth) or smooth <= 0:
        raise ValueError("Dice smoothing must be finite and positive")
    probabilities = torch.sigmoid(logits.float())
    truth = target.float()
    dimensions = (1, 2, 3)
    intersection = (probabilities * truth).sum(dim=dimensions)
    denominator = probabilities.sum(dim=dimensions) + truth.sum(dim=dimensions)
    return (1.0 - (2.0 * intersection + smooth) / (denominator + smooth)).mean()


class BCEDiceLoss(nn.Module):
    """Unweighted BCEWithLogitsLoss + soft Dice loss (smoothing=1), in FP32."""

    def __init__(self) -> None:
        super().__init__()
        self.bce = nn.BCEWithLogitsLoss()

    def forward(self, logits: Tensor, target: Tensor) -> Tensor:
        _validate_shapes(logits, target)
        logits, target = logits.float(), target.float()
        return self.bce(logits, target) + soft_dice_loss(logits, target)
