"""Private research execution, deliberately bypassing clinical/artifact persistence."""

import os
from dataclasses import asdict

import numpy as np

from app.api.dependencies.services import get_segmentation_orchestrator
from app.core.errors.research import ResearchContractMismatchError, ResearchModelUnavailableError
from app.inference.moe_bundle import (
    ARCHITECTURE,
    CHECKPOINT_SHA256,
    DATA_MANIFEST_SHA256,
    TRAINING_SOURCE_SHA256,
    validate_moe_manifest,
)
from app.postprocessing.mask_ops import remove_small_components
from app.preprocessing.research_input import ResearchUpload, prepare_research_upload
from app.schemas.internal.segmentation import RawInferenceOutput
from app.schemas.requests.research import ResearchSegmentationRequest
from app.schemas.responses.research import (
    ResearchBoundingBox,
    ResearchContourPoint,
    ResearchMeasurements,
    ResearchModelDescriptor,
    ResearchOriginalSize,
    ResearchProcessing,
    ResearchQualityGate,
    ResearchRegion,
    ResearchSegmentationResponse,
)
from app.services.orchestration.segmentation import SegmentationOrchestrator
from app.services.storage.research_artifacts import encode_research_artifacts

FIXED_BATCH2_MANIFEST_SHA256 = "1d6e1fed9338eb1735fe3a442b1626f7fc0f7a9b06048caf53815f2eadc37669"


def _validated_model(orchestrator: SegmentationOrchestrator) -> ResearchModelDescriptor:
    model = ResearchModelDescriptor.model_validate(orchestrator.pipeline.get_model_descriptor())
    expected = {
        "name": "moe-unet-E3-seed42-research",
        "version": f"research-{FIXED_BATCH2_MANIFEST_SHA256[:16]}",
        "backend": "torch_unet",
        "device": "mps",
        "input_height": 256,
        "input_width": 256,
        "in_channels": 1,
        "output_classes": 1,
        "weights_loaded": True,
        "intended_use": "research",
        "bundle_manifest_sha256": FIXED_BATCH2_MANIFEST_SHA256,
        "supported_image_types": ["ULTRASOUND"],
        "architecture_id": ARCHITECTURE,
        "routing_mode": "dynamic_soft",
        "experiment": "E3",
        "seed": 42,
        "checkpoint_epoch": 29,
        "checkpoint_sha256": CHECKPOINT_SHA256,
        "training_source_sha256": TRAINING_SOURCE_SHA256,
        "training_manifest_sha256": DATA_MANIFEST_SHA256,
        "dtype": "float32",
        "min_region_pixels": 64,
        "inference_batch_size": 2,
        "single_image_policy": "duplicate_single_return_first",
    }
    if model.model_dump() != expected or os.environ.get("PYTORCH_ENABLE_MPS_FALLBACK") not in (
        None, "", "0"
    ):
        raise ValueError("Research backend profile mismatch")

    # Check the actual stages, not just the advertised model identity.
    for stage in (
        orchestrator,
        orchestrator.pipeline,
        orchestrator.pipeline.backend,
        orchestrator.pipeline.image_preprocessor,
        orchestrator.assembler,
        orchestrator.quality_gate,
    ):
        settings = stage.settings
        fixed = {
            "inference_backend": "torch_unet",
            "device": "mps",
            "input_height": 256,
            "input_width": 256,
            "in_channels": 1,
            "output_classes": 1,
            "base_channels": 32,
            "lesion_class_index": 0,
            "probability_threshold": 0.5,
            "min_region_pixels": 64,
            "pixel_spacing_mm": None,
            "allow_random_weights": False,
            "bundle_manifest_sha256": FIXED_BATCH2_MANIFEST_SHA256,
        }
        if any(getattr(settings, key) != value for key, value in fixed.items()):
            raise ValueError("Research processing profile mismatch")
        validate_moe_manifest(settings.bundle_manifest)
    return model


def _validate_output(output: RawInferenceOutput, upload: ResearchUpload) -> None:
    shape = (upload.image.height, upload.image.width)
    image = output.loaded_image
    probability = output.probability_map
    mask = output.binary_mask
    if (
        output.request != upload.request
        or (image.height, image.width) != shape
        or image.preview_rgb.dtype != np.uint8
        or image.preview_rgb.shape != (*shape, 3)
        or not np.array_equal(image.preview_rgb, upload.image.preview_rgb)
        or not np.array_equal(image.grayscale, upload.image.grayscale)
        or not isinstance(probability, np.ndarray)
        or probability.shape != shape
        or probability.dtype != np.float32
        or not np.isfinite(probability).all()
        or np.any((probability < 0) | (probability > 1))
        or not isinstance(mask, np.ndarray)
        or mask.shape != shape
        or mask.dtype != np.uint8
        or not np.isin(mask, (0, 1)).all()
        or output.class_index != 0
        or output.class_name != "target_region"
        or output.label != "ultrasound-target-region"
    ):
        raise ValueError("Invalid research pipeline output")
    expected = remove_small_components((probability >= 0.5).astype(np.uint8), 64)
    if not np.array_equal(mask, expected):
        raise ValueError("Research mask does not match original-resolution BFS64")


def _regions(orchestrator: SegmentationOrchestrator, output: RawInferenceOutput):
    assembled = orchestrator.assembler.assemble(output)
    regions = []
    for region in assembled:
        if (
            region.severity != "not_assessed"
            or region.estimated_size_mm is not None
            or region.label != output.label
            or region.width_px > output.loaded_image.width
            or region.height_px > output.loaded_image.height
        ):
            raise ValueError("Invalid research region semantics")
        regions.append(
            ResearchRegion(
                region_id=region.region_id,
                class_name=region.class_name,
                label=region.label,
                location=region.location,
                coverage_percent=region.coverage_percent,
                pixel_count=region.pixel_count,
                width_px=region.width_px,
                height_px=region.height_px,
                # The legacy assembler rounds this probability, but it is never calibration.
                mean_foreground_probability=region.confidence,
                calibrated_confidence=None,
                confidence_calibrated=False,
                estimated_size_mm=None,
                physical_area_mm2=None,
                bounding_box=ResearchBoundingBox(**asdict(region.bounding_box)),
                contour=[ResearchContourPoint(**asdict(point)) for point in region.contour],
            )
        )
    if sum(region.pixel_count for region in regions) != int(output.binary_mask.sum()):
        raise ValueError("Research regions do not cover the foreground")
    return assembled, regions


def run_research_segmentation(request: ResearchSegmentationRequest) -> ResearchSegmentationResponse:
    # Do not acquire the cached orchestrator until all input bytes have been validated.
    upload = prepare_research_upload(request)
    try:
        orchestrator = get_segmentation_orchestrator()
        model = _validated_model(orchestrator)
        output = orchestrator.pipeline.run(upload.request)
        if _validated_model(orchestrator) != model:
            raise ValueError("Research backend changed during inference")
    except Exception:
        raise ResearchModelUnavailableError() from None

    try:
        _validate_output(output, upload)
        assembled, regions = _regions(orchestrator, output)
        decision = orchestrator.quality_gate.evaluate(output, assembled)
        quality = ResearchQualityGate(status=decision.status, reason=decision.reason)
        foreground = output.binary_mask.astype(bool)
        count = int(np.count_nonzero(foreground))
        if count == 0:
            width_px = height_px = 0
            mean = None
            if regions or quality.status != "FAIL":
                raise ValueError("Empty foreground must fail the quality gate")
        else:
            ys, xs = np.nonzero(foreground)
            width_px = int(xs.max() - xs.min() + 1)
            height_px = int(ys.max() - ys.min() + 1)
            mean = float(output.probability_map[foreground].mean(dtype=np.float64))

        return ResearchSegmentationResponse(
            input_sha256=upload.sha256,
            original_size=ResearchOriginalSize(
                width=upload.image.width, height=upload.image.height
            ),
            model=model,
            processing=ResearchProcessing(),
            measurements=ResearchMeasurements(
                foreground_pixels=count,
                foreground_area_px2=count,
                width_px=width_px,
                height_px=height_px,
                mean_foreground_probability=mean,
                calibrated_confidence=None,
                confidence_calibrated=False,
                estimated_size_mm=None,
                pixel_spacing_mm=None,
                physical_area_mm2=None,
            ),
            quality_gate=quality,
            status={"PASS": "completed", "LIMITED": "limited", "FAIL": "failed"}[quality.status],
            regions=regions,
            artifacts=encode_research_artifacts(
                output.loaded_image.preview_rgb, output.binary_mask
            ),
        )
    except Exception:
        raise ResearchContractMismatchError() from None
