"""Explicit, bounded resource accounting; FLOPs are not a hardware benchmark."""

from __future__ import annotations

import hashlib
import resource
import time
from pathlib import Path

import torch
from torch import nn


def synchronize(device: torch.device) -> None:
    if device.type == "mps":
        torch.mps.synchronize()


def source_fingerprint(root: Path | None = None) -> str:
    root = root or Path(__file__).resolve().parents[1]
    files = sorted((root / "moe_unet_research").rglob("*.py"))
    files += sorted((root / "configs").glob("*.yaml"))
    digest = hashlib.sha256()
    for path in files:
        digest.update(str(path.relative_to(root)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def model_resources(model: nn.Module, size: int, device: torch.device) -> dict:
    """Count Conv/ConvTranspose/Linear MACs only; report 2 FLOPs/MAC convention.

    Convolution counts full nominal kernels (including padded positions). Bias,
    normalization, activation, pooling, interpolation, routing softmax, and fusion
    elementwise work are excluded, so this is not a total-operator FLOP count.
    """
    macs = 0
    hooks = []

    def count(module, inputs, output):
        nonlocal macs
        if isinstance(module, nn.Conv2d):
            macs += (
                output.numel()
                * (module.in_channels // module.groups)
                * (module.kernel_size[0] * module.kernel_size[1])
            )
        elif isinstance(module, nn.ConvTranspose2d):
            macs += (
                inputs[0].numel()
                * (module.out_channels // module.groups)
                * (module.kernel_size[0] * module.kernel_size[1])
            )
        else:
            macs += output.numel() * module.in_features

    for module in model.modules():
        if isinstance(module, (nn.Conv2d, nn.ConvTranspose2d, nn.Linear)):
            hooks.append(module.register_forward_hook(count))
    model.eval()
    value = torch.zeros(1, 1, size, size, device=device)
    try:
        with torch.inference_mode():
            model(value)
            synchronize(device)
    finally:
        for hook in hooks:
            hook.remove()
    with torch.inference_mode():
        for _ in range(3):
            model(value)
        synchronize(device)
        start = time.perf_counter()
        for _ in range(10):
            model(value)
        synchronize(device)
    return {
        "parameters": sum(p.numel() for p in model.parameters()),
        "trainable_parameters": sum(
            p.numel() for p in model.parameters() if p.requires_grad
        ),
        "conv_linear_macs_per_image": macs,
        "conv_linear_flops_per_image": 2 * macs,
        "flop_convention": "2*MAC; Conv2d/ConvTranspose2d/Linear only; nominal padded kernels",
        "inference_ms_batch1": (time.perf_counter() - start) * 1000 / 10,
        "timing_protocol": "3 warmup + 10 synchronized model-only batch1 forwards; no IO/preprocess",
    }


def memory_snapshot(device: torch.device) -> dict:
    # On macOS ru_maxrss is bytes. MPS readings are snapshots, not exact peaks.
    values = {
        "process_lifetime_peak_rss_bytes_macos": resource.getrusage(
            resource.RUSAGE_SELF
        ).ru_maxrss
    }
    if device.type == "mps":
        values.update(
            mps_allocated_bytes=torch.mps.current_allocated_memory(),
            mps_driver_bytes=torch.mps.driver_allocated_memory(),
        )
    return values
