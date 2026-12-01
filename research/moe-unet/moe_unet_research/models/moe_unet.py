"""Capacity control (E1), fixed averaging (E2), and soft routing (E3)."""

from __future__ import annotations

import torch
from torch import Tensor, nn

from .experts import ResidualBottleneck
from .router import SoftRouter
from .unet_baseline import UNet2D


class SerialUNet(UNet2D):
    """E1: three ordinary residual blocks applied sequentially at x5."""

    def __init__(self, base_channels: int = 32, expert_width: int = 64):
        # All encoder/decoder parameters must be constructed before extra blocks.
        super().__init__(base_channels=base_channels)
        self.blocks = nn.Sequential(
            *(ResidualBottleneck(base_channels * 16, expert_width) for _ in range(3))
        )

    def forward(self, value: Tensor) -> Tensor:
        features, skips = self.encode(value)
        return self.decode(self.blocks(features), skips)


class MoEUNet(UNet2D):
    """Three parallel residual experts, averaged (E2) or softly routed (E3).

    Details expose post-residual bottleneck outputs as N x 3 x C x h x w.
    E2 reports its fixed uniform weights; E0/E1 have neither experts nor routing.
    No medical meaning is assigned to any expert.
    """

    def __init__(
        self,
        base_channels: int = 32,
        expert_width: int = 64,
        router_hidden: int = 32,
        *,
        routed: bool = False,
    ):
        super().__init__(base_channels=base_channels)
        channels = base_channels * 16
        self.experts = nn.ModuleList(
            ResidualBottleneck(channels, expert_width, dilation=dilation)
            for dilation in (1, 2, 3)
        )
        self.router = SoftRouter(channels, router_hidden) if routed else None

    def forward_details(self, value: Tensor) -> dict[str, Tensor | None]:
        features, skips = self.encode(value)
        expert_features = torch.stack(
            [expert(features) for expert in self.experts], dim=1
        )
        weights = (
            self.router(features)
            if self.router is not None
            else features.new_full((features.shape[0], 3), 1.0 / 3.0)
        )
        mixed = (expert_features * weights[:, :, None, None, None]).sum(dim=1)
        return {
            "logits": self.decode(mixed, skips),
            "router_weights": weights,
            "expert_features": expert_features,
        }

    def forward(self, value: Tensor) -> Tensor:
        return self.forward_details(value)["logits"]
