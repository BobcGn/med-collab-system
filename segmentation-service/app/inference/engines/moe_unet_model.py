"""Inference architecture for the frozen BUS-BRA E3 research checkpoint."""
from __future__ import annotations

import torch
from torch import Tensor, nn

from app.inference.engines.unet_model import UNet2D


class ResidualBottleneck(nn.Module):
    def __init__(self, channels: int, width: int, dilation: int):
        super().__init__()
        self.block = nn.Sequential(
            nn.Conv2d(channels, width, kernel_size=1, bias=False),
            nn.BatchNorm2d(width),
            nn.ReLU(inplace=True),
            nn.Conv2d(width, width, kernel_size=3, padding=dilation,
                      dilation=dilation, bias=False),
            nn.BatchNorm2d(width),
            nn.ReLU(inplace=True),
            nn.Conv2d(width, channels, kernel_size=1, bias=False),
            nn.BatchNorm2d(channels),
        )

    def forward(self, value: Tensor) -> Tensor:
        return value + self.block(value)


class SoftRouter(nn.Module):
    def __init__(self, channels: int, hidden: int):
        super().__init__()
        self.pool = nn.AdaptiveAvgPool2d(1)
        self.mlp = nn.Sequential(nn.Linear(channels, hidden), nn.ReLU(), nn.Linear(hidden, 3))
        nn.init.zeros_(self.mlp[-1].weight)
        nn.init.zeros_(self.mlp[-1].bias)

    def forward(self, features: Tensor) -> Tensor:
        return self.mlp(self.pool(features).flatten(1)).softmax(dim=1)


class MoEUNet(UNet2D):
    def __init__(self):
        super().__init__(in_channels=1, out_channels=1, base_channels=32)
        self.experts = nn.ModuleList(
            ResidualBottleneck(512, 64, dilation) for dilation in (1, 2, 3)
        )
        self.router = SoftRouter(512, 32)

    def encode(self, value: Tensor) -> tuple[Tensor, tuple[Tensor, ...]]:
        x1 = self.input_block(value)
        x2 = self.down1(x1)
        x3 = self.down2(x2)
        x4 = self.down3(x3)
        return self.bottom(x4), (x1, x2, x3, x4)

    def decode(self, features: Tensor, skips: tuple[Tensor, ...]) -> Tensor:
        x1, x2, x3, x4 = skips
        value = self.up1(features, x4)
        value = self.up2(value, x3)
        value = self.up3(value, x2)
        value = self.up4(value, x1)
        return self.output(value)

    def forward_details(self, value: Tensor) -> dict[str, Tensor]:
        features, skips = self.encode(value)
        expert_features = torch.stack([expert(features) for expert in self.experts], dim=1)
        weights = self.router(features)
        mixed = (expert_features * weights[:, :, None, None, None]).sum(dim=1)
        return {"logits": self.decode(mixed, skips), "router_weights": weights,
                "expert_features": expert_features}

    def forward(self, value: Tensor) -> Tensor:
        return self.forward_details(value)["logits"]
