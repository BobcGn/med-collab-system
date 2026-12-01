from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class ModelDescriptor:
    """Describe the currently active model backend and runtime characteristics."""

    name: str
    version: str
    backend: str
    device: str
    input_height: int
    input_width: int
    in_channels: int
    output_classes: int
    weights_path: str | None
    weights_loaded: bool
    intended_use: str = "unspecified"
    bundle_manifest_sha256: str | None = None
    supported_image_types: list[str] = field(default_factory=list)
    architecture_id: str | None = None
    routing_mode: str | None = None
    experiment: str | None = None
    seed: int | None = None
    checkpoint_epoch: int | None = None
    checkpoint_sha256: str | None = None
    training_source_sha256: str | None = None
    training_manifest_sha256: str | None = None
    dtype: str | None = None
    min_region_pixels: int | None = None
    inference_batch_size: int | None = None
    single_image_policy: str | None = None
