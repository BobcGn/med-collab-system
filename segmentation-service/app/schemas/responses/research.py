"""Private, pixel-only research result. No filesystem or clinical identity fields."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ResearchResponseModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class ResearchModelDescriptor(ResearchResponseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, allow_inf_nan=False, from_attributes=True
    )

    name: str
    version: str
    backend: str
    device: str
    input_height: int
    input_width: int
    in_channels: int
    output_classes: int
    weights_loaded: bool
    intended_use: str
    bundle_manifest_sha256: str
    supported_image_types: list[str]
    architecture_id: str
    routing_mode: str
    experiment: str
    seed: int
    checkpoint_epoch: int
    checkpoint_sha256: str
    training_source_sha256: str
    training_manifest_sha256: str
    dtype: str
    min_region_pixels: int
    inference_batch_size: int
    single_image_policy: str


class ResearchOriginalSize(ResearchResponseModel):
    width: int = Field(gt=0)
    height: int = Field(gt=0)


class ResearchProcessing(ResearchResponseModel):
    probability_threshold: Literal[0.5] = 0.5
    min_region_pixels: Literal[64] = 64
    connectivity: Literal[4] = 4
    resolution: Literal["original_image"] = "original_image"


class ResearchMeasurements(ResearchResponseModel):
    foreground_pixels: int = Field(ge=0)
    foreground_area_px2: int = Field(ge=0)
    width_px: int = Field(ge=0)
    height_px: int = Field(ge=0)
    mean_foreground_probability: float | None = Field(ge=0.0, le=1.0)
    calibrated_confidence: None
    confidence_calibrated: Literal[False]
    estimated_size_mm: None
    pixel_spacing_mm: None
    physical_area_mm2: None


class ResearchQualityGate(ResearchResponseModel):
    status: Literal["PASS", "LIMITED", "FAIL"]
    reason: str = Field(min_length=1)


class ResearchBoundingBox(ResearchResponseModel):
    left_percent: float = Field(ge=0.0, le=100.0)
    top_percent: float = Field(ge=0.0, le=100.0)
    width_percent: float = Field(gt=0.0, le=100.0)
    height_percent: float = Field(gt=0.0, le=100.0)


class ResearchContourPoint(ResearchResponseModel):
    x_percent: float = Field(ge=0.0, le=100.0)
    y_percent: float = Field(ge=0.0, le=100.0)


class ResearchRegion(ResearchResponseModel):
    region_id: str
    class_name: Literal["target_region"]
    label: str
    location: str
    coverage_percent: float = Field(gt=0.0, le=100.0)
    pixel_count: int = Field(ge=64)
    width_px: int = Field(gt=0)
    height_px: int = Field(gt=0)
    mean_foreground_probability: float = Field(ge=0.0, le=1.0)
    calibrated_confidence: None
    confidence_calibrated: Literal[False]
    estimated_size_mm: None
    physical_area_mm2: None
    bounding_box: ResearchBoundingBox
    contour: list[ResearchContourPoint]


class ResearchPng(ResearchResponseModel):
    mime_type: Literal["image/png"] = "image/png"
    base64: str = Field(min_length=1)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class ResearchMaskPng(ResearchPng):
    raster_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class ResearchArtifacts(ResearchResponseModel):
    mask: ResearchMaskPng
    overlay: ResearchPng


class ResearchSegmentationResponse(ResearchResponseModel):
    schema_version: Literal[1] = 1
    intended_use: Literal["research"] = "research"
    image_type: Literal["ULTRASOUND"] = "ULTRASOUND"
    input_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    original_size: ResearchOriginalSize
    model: ResearchModelDescriptor
    processing: ResearchProcessing
    measurements: ResearchMeasurements
    quality_gate: ResearchQualityGate
    status: Literal["completed", "limited", "failed"]
    regions: list[ResearchRegion]
    artifacts: ResearchArtifacts
