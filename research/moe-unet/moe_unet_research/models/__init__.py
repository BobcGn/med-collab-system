"""Isolated E0–E3 U-Net research models."""

from torch import nn

from .moe_unet import MoEUNet, SerialUNet
from .unet_baseline import UNet2D

__all__ = ["build_model"]


def build_model(
    experiment: str,
    base_channels: int = 32,
    expert_width: int = 64,
    router_hidden: int = 32,
) -> nn.Module:
    """Build a single-input/single-logit model without touching production code."""
    if experiment not in ("E0", "E1", "E2", "E3"):
        raise ValueError(
            f"Unknown experiment {experiment!r}; expected E0, E1, E2, or E3"
        )
    for name, value in (
        ("base_channels", base_channels),
        ("expert_width", expert_width),
        ("router_hidden", router_hidden),
    ):
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            raise ValueError(f"{name} must be a positive integer")
    if experiment == "E0":
        return UNet2D(base_channels=base_channels)
    if experiment == "E1":
        return SerialUNet(base_channels=base_channels, expert_width=expert_width)
    return MoEUNet(
        base_channels=base_channels,
        expert_width=expert_width,
        router_hidden=router_hidden,
        routed=experiment == "E3",
    )
