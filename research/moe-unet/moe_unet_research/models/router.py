"""Dense, image-level soft routing over three bottleneck experts."""

from __future__ import annotations

from torch import Tensor, nn


class SoftRouter(nn.Module):
    def __init__(self, channels: int, hidden: int):
        super().__init__()
        self.pool = nn.AdaptiveAvgPool2d(1)
        self.mlp = nn.Sequential(
            nn.Linear(channels, hidden),
            nn.ReLU(),
            nn.Linear(hidden, 3),
        )
        # Start at exactly uniform routing without changing expert initialization.
        nn.init.zeros_(self.mlp[-1].weight)
        nn.init.zeros_(self.mlp[-1].bias)

    def forward(self, features: Tensor) -> Tensor:
        return self.mlp(self.pool(features).flatten(1)).softmax(dim=1)
