"""Lightweight residual blocks; dilation describes receptive field, not semantics."""

from __future__ import annotations

from torch import Tensor, nn


class ResidualBottleneck(nn.Module):
    """C -> width -> width -> C residual branch, with no post-add activation."""

    def __init__(self, channels: int, width: int, dilation: int = 1):
        super().__init__()
        self.block = nn.Sequential(
            nn.Conv2d(channels, width, kernel_size=1, bias=False),
            nn.BatchNorm2d(width),
            nn.ReLU(inplace=True),
            nn.Conv2d(
                width,
                width,
                kernel_size=3,
                padding=dilation,
                dilation=dilation,
                bias=False,
            ),
            nn.BatchNorm2d(width),
            nn.ReLU(inplace=True),
            nn.Conv2d(width, channels, kernel_size=1, bias=False),
            nn.BatchNorm2d(channels),
        )

    def forward(self, value: Tensor) -> Tensor:
        return value + self.block(value)
