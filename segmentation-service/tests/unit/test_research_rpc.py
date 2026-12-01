"""Private RPC contracts using NumPy-only backends, never real weights or model code."""

import base64
import hashlib
import io
import sys
import threading
from dataclasses import asdict, replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from app.api.router import api_router
from app.core.config.settings import Settings
from app.core.errors.exceptions import InferenceUnavailableError
from app.domain.entities.model import ModelDescriptor
from app.domain.entities.segmentation import QualityGateDecision
from app.inference.backends.base import SegmentationBackend
from app.inference.moe_bundle import (
    CHECKPOINT_SHA256,
    DATA_MANIFEST_SHA256,
    TRAINING_SOURCE_SHA256,
    moe_manifest,
)
from app.inference.pipelines.segmentation_pipeline import SegmentationPipeline
from app.postprocessing.assembler import SegmentationAssembler
from app.preprocessing import research_input
from app.schemas.internal.segmentation import BackendPrediction
from app.schemas.requests.research import (
    MAX_RESEARCH_DECODED_BYTES,
    MAX_RESEARCH_ENCODED_BYTES,
    ResearchSegmentationRequest,
)
from app.services.orchestration import research as research_service
from app.services.orchestration.segmentation import SegmentationOrchestrator
from app.services.quality.gate import QualityGateService

TOKEN = "synthetic-internal-service-token-0123456789"
HEADERS = {"X-Research-Service-Token": TOKEN}
PATH = "/api/v1/research/segment"
PRIVATE_PATH = "/private/fixture/never-read.pt"


def image_request(*, image_format="PNG", orientation=None, shape=(48, 80)):
    y, x = np.indices(shape)
    pixels = np.stack((x * 3 % 256, y * 5 % 256, (x + y) * 2 % 256), axis=-1).astype(np.uint8)
    image = Image.fromarray(pixels)
    options = {}
    if orientation is not None:
        exif = Image.Exif()
        exif[274] = orientation
        options["exif"] = exif
    buffer = io.BytesIO()
    image.save(buffer, format=image_format, **options)
    raw = buffer.getvalue()
    mime = "image/jpeg" if image_format == "JPEG" else "image/png"
    return {"image_data_url": f"data:{mime};base64," + base64.b64encode(raw).decode()}, raw


def synthetic_settings():
    settings = Settings(
        inference_backend="torch_unet",
        device="mps",
        input_height=256,
        input_width=256,
        in_channels=1,
        output_classes=1,
        base_channels=32,
        probability_threshold=0.5,
        min_region_pixels=64,
        allow_random_weights=False,
        pixel_spacing_mm=None,
        return_artifacts=True,
    )
    # In-memory manifest fixture; no model path, file hash, or checkpoint read occurs.
    settings._bundle_manifest = moe_manifest("synthetic-never-read.pt")
    settings._bundle_manifest_sha256 = research_service.FIXED_BATCH2_MANIFEST_SHA256
    return settings


def synthetic_descriptor():
    digest = research_service.FIXED_BATCH2_MANIFEST_SHA256
    return ModelDescriptor(
        name="moe-unet-E3-seed42-research",
        version=f"research-{digest[:16]}",
        backend="torch_unet",
        device="mps",
        input_height=256,
        input_width=256,
        in_channels=1,
        output_classes=1,
        weights_path=PRIVATE_PATH,
        weights_loaded=True,
        intended_use="research",
        bundle_manifest_sha256=digest,
        supported_image_types=["ULTRASOUND"],
        architecture_id="moe_unet_soft_v1",
        routing_mode="dynamic_soft",
        experiment="E3",
        seed=42,
        checkpoint_epoch=29,
        checkpoint_sha256=CHECKPOINT_SHA256,
        training_source_sha256=TRAINING_SOURCE_SHA256,
        training_manifest_sha256=DATA_MANIFEST_SHA256,
        dtype="float32",
        min_region_pixels=64,
        inference_batch_size=2,
        single_image_policy="duplicate_single_return_first",
    )


class SyntheticBackend(SegmentationBackend):
    """No Torch dependency; the MPS descriptor is a synthetic protocol fixture only."""

    def __init__(self, settings):
        self.settings = settings
        self.descriptor = synthetic_descriptor()
        self.probability = np.full((256, 256), 0.15, dtype=np.float32)
        self.probability[:96, :64] = 0.731234
        self.probability[160:224, 160:240] = 0.918765
        self.requests = []
        self.thread_ids = []
        self.error = None

    def describe_model(self):
        return self.descriptor

    def predict(self, prepared):
        self.requests.append(prepared)
        self.thread_ids.append(threading.get_ident())
        assert prepared.tensor.shape == (1, 256, 256)
        assert prepared.tensor.dtype == np.float32
        if self.error:
            raise self.error
        return BackendPrediction(
            probability_map=self.probability.copy(),
            class_index=0,
            class_name="target_region",
            label="ultrasound-target-region",
            inference_ms=0,
        )


@pytest.fixture
def rpc(monkeypatch):
    monkeypatch.setenv("SEGMENTATION_RESEARCH_ENABLED", "true")
    monkeypatch.setenv("SEGMENTATION_RESEARCH_INTERNAL_TOKEN", TOKEN)
    monkeypatch.delenv("PYTORCH_ENABLE_MPS_FALLBACK", raising=False)
    acquire = Mock(side_effect=AssertionError("Backend must not be acquired"))
    monkeypatch.setattr(research_service, "get_segmentation_orchestrator", acquire)
    application = FastAPI()
    application.include_router(api_router, prefix="/api/v1")
    # No application lifespan, sockets, dependency resolution, or services are started.
    with TestClient(application) as client:
        yield SimpleNamespace(client=client, app=application, acquire=acquire)


@pytest.fixture
def synthetic(rpc):
    settings = synthetic_settings()
    backend = SyntheticBackend(settings)
    pipeline = SegmentationPipeline(settings, backend)
    run_pipeline = pipeline.run
    outputs = []

    def capture(request):
        output = run_pipeline(request)
        outputs.append(output)
        return output

    pipeline.run = Mock(side_effect=capture)
    normalizer = Mock()
    storage = Mock()
    storage.persist.side_effect = AssertionError("Private RPC must not write legacy artifacts")
    orchestrator = SegmentationOrchestrator(
        settings=settings,
        normalizer=normalizer,
        pipeline=pipeline,
        assembler=SegmentationAssembler(settings),
        quality_gate=QualityGateService(settings),
        artifact_storage=storage,
    )
    rpc.acquire.side_effect = None
    rpc.acquire.return_value = orchestrator
    return SimpleNamespace(
        backend=backend,
        orchestrator=orchestrator,
        storage=storage,
        normalizer=normalizer,
        outputs=outputs,
        run_pipeline=run_pipeline,
    )


def assert_error(response, status, code):
    assert response.status_code == status, response.text
    assert response.json()["error_code"] == code
    assert response.json()["detail"] is None
    assert TOKEN not in response.text
    assert PRIVATE_PATH not in response.text
    assert "Traceback" not in response.text
    assert "image_data_url" not in response.text
    assert response.headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize(
    "enabled,configured",
    [
        (None, TOKEN),
        ("false", TOKEN),
        ("1", TOKEN),
        ("true", None),
        ("true", ""),
        ("true", "x" * 31),
        ("true", " " * 32),
    ],
)
def test_default_off_or_unconfigured_rejects_before_backend(rpc, monkeypatch, enabled, configured):
    for name, value in (
        ("SEGMENTATION_RESEARCH_ENABLED", enabled),
        ("SEGMENTATION_RESEARCH_INTERNAL_TOKEN", configured),
    ):
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)
    response = rpc.client.post(PATH, json=image_request()[0], headers=HEADERS)
    assert_error(response, 503, "RESEARCH_MODEL_UNAVAILABLE")
    rpc.acquire.assert_not_called()


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"X-Research-Service-Token": "incorrect"},
        {"X-Research-Service-Token": "x" * len(TOKEN)},
        [("X-Research-Service-Token", TOKEN), ("X-Research-Service-Token", TOKEN)],
        {"Authorization": f"Bearer {TOKEN}"},
    ],
)
def test_bad_credentials_reject_even_invalid_json_before_backend(rpc, headers):
    response = rpc.client.post(PATH, content=b"not JSON", headers=headers)
    assert_error(response, 401, "UNAUTHORIZED")
    rpc.acquire.assert_not_called()


def test_authentication_uses_constant_time_comparison(rpc, monkeypatch):
    from app.api.dependencies import research_auth

    compare = Mock(wraps=research_auth.hmac.compare_digest)
    monkeypatch.setattr(research_auth.hmac, "compare_digest", compare)
    response = rpc.client.post(PATH, json={}, headers={"X-Research-Service-Token": "bad"})
    assert_error(response, 401, "UNAUTHORIZED")
    compare.assert_called_once_with(b"bad", TOKEN.encode())
    rpc.acquire.assert_not_called()


@pytest.mark.parametrize(
    "field",
    [
        "owner",
        "owner_user_id",
        "hospital_id",
        "patient_id",
        "patient_name",
        "image_type",
        "url",
        "local_file",
        "image",
        "source_type",
        "options",
        "weights_path",
    ],
)
def test_unknown_identity_source_or_override_fields_are_forbidden(rpc, field):
    request, _ = image_request()
    request[field] = PRIVATE_PATH
    response = rpc.client.post(PATH, json=request, headers=HEADERS)
    assert_error(response, 422, "INVALID_RESEARCH_REQUEST")
    rpc.acquire.assert_not_called()


@pytest.mark.parametrize(
    "body",
    [
        {},
        [],
        {"image_data_url": None},
        {"image_data_url": 123},
        {"image_data_url": True},
        {"image_data_url": ""},
    ],
)
def test_strict_request_shape_and_types(rpc, body):
    response = rpc.client.post(PATH, json=body, headers=HEADERS)
    assert_error(response, 422, "INVALID_RESEARCH_REQUEST")
    rpc.acquire.assert_not_called()


def test_malformed_json_is_sanitized_after_auth(rpc):
    response = rpc.client.post(PATH, content=b'{"image_data_url":', headers=HEADERS)
    assert_error(response, 422, "INVALID_RESEARCH_REQUEST")
    rpc.acquire.assert_not_called()


def test_invalid_json_byte_encoding_is_malformed_input_not_model_failure(rpc):
    response = rpc.client.post(
        PATH,
        content=b'{"image_data_url":"\xff"}',
        headers={**HEADERS, "Content-Type": "application/json"},
    )
    assert_error(response, 422, "INVALID_RESEARCH_REQUEST")
    rpc.acquire.assert_not_called()


def test_encoded_limit_rejects_before_backend(rpc):
    assert ResearchSegmentationRequest(image_data_url="a" * MAX_RESEARCH_ENCODED_BYTES)
    response = rpc.client.post(
        PATH, json={"image_data_url": "a" * (MAX_RESEARCH_ENCODED_BYTES + 1)}, headers=HEADERS
    )
    assert_error(response, 422, "INVALID_RESEARCH_REQUEST")
    rpc.acquire.assert_not_called()


def test_decoded_limit_rejects_within_encoded_limit_before_backend(rpc):
    reference = (
        "data:image/png;base64,"
        + base64.b64encode(b"\0" * (MAX_RESEARCH_DECODED_BYTES + 1)).decode()
    )
    assert len(reference) < MAX_RESEARCH_ENCODED_BYTES
    response = rpc.client.post(PATH, json={"image_data_url": reference}, headers=HEADERS)
    assert_error(response, 422, "INVALID_RESEARCH_REQUEST")
    rpc.acquire.assert_not_called()


@pytest.mark.parametrize("image_format", ["PNG", "JPEG"])
@pytest.mark.parametrize("orientation", [0, 2, 3, 4, 5, 6, 7, 8])
def test_exif_orientation_is_rejected_not_rotated_before_backend(rpc, image_format, orientation):
    response = rpc.client.post(
        PATH,
        json=image_request(image_format=image_format, orientation=orientation)[0],
        headers=HEADERS,
    )
    assert_error(response, 422, "INVALID_RESEARCH_REQUEST")
    rpc.acquire.assert_not_called()


@pytest.mark.parametrize(
    "reference",
    [
        "https://example.invalid/image.png",
        "/private/image.png",
        "file:///private/image.png",
        "data:image/png,%89PNG",
        "data:image/png;base64,",
        "data:image/png;base64,@@@",
        "data:text/plain;base64,aGVsbG8=",
        "data:image/png;base64,aGVsbG8=",
        "data:image/png;base64,\N{SNOWMAN}",
    ],
)
def test_only_valid_png_or_jpeg_data_urls_are_accepted(rpc, reference):
    response = rpc.client.post(PATH, json={"image_data_url": reference}, headers=HEADERS)
    assert_error(response, 422, "INVALID_RESEARCH_REQUEST")
    rpc.acquire.assert_not_called()


@pytest.mark.parametrize("kind", ["gif", "mislabeled_jpeg", "truncated_png", "truncated_jpeg"])
def test_decoded_format_must_match_mime_and_be_a_complete_raster(rpc, kind):
    request, raw = image_request(image_format="JPEG" if "jpeg" in kind else "PNG")
    if kind == "gif":
        buffer = io.BytesIO()
        Image.new("L", (8, 9)).save(buffer, format="GIF")
        raw = buffer.getvalue()
    elif kind.startswith("truncated"):
        raw = raw[: len(raw) // 2]
    request["image_data_url"] = "data:image/png;base64," + base64.b64encode(raw).decode()
    if kind == "truncated_jpeg":
        request["image_data_url"] = request["image_data_url"].replace("image/png", "image/jpeg")
    response = rpc.client.post(PATH, json=request, headers=HEADERS)
    assert_error(response, 422, "INVALID_RESEARCH_REQUEST")
    rpc.acquire.assert_not_called()


@pytest.mark.parametrize("image_format", ["PNG", "JPEG"])
def test_valid_rpc_preserves_bytes_original_raster_model_null_semantics_and_no_writes(
    rpc, synthetic, monkeypatch, image_format
):
    request, raw = image_request(image_format=image_format, orientation=1)
    monkeypatch.setattr(research_input, "MAX_RESEARCH_DECODED_BYTES", len(raw))
    monkeypatch.setattr(
        research_input, "MAX_RESEARCH_ENCODED_BYTES", len(request["image_data_url"])
    )
    response = rpc.client.post(PATH, json=request, headers=HEADERS)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["schema_version"] == 1
    assert result["intended_use"] == "research"
    assert result["image_type"] == "ULTRASOUND"
    assert result["input_sha256"] == hashlib.sha256(raw).hexdigest()
    assert result["original_size"] == {"width": 80, "height": 48}
    expected_model = asdict(synthetic.backend.descriptor)
    expected_model.pop("weights_path")
    assert result["model"] == expected_model
    assert result["processing"] == {
        "probability_threshold": 0.5,
        "min_region_pixels": 64,
        "connectivity": 4,
        "resolution": "original_image",
    }
    assert result["status"] == "completed"
    assert result["quality_gate"]["status"] == "PASS"
    assert response.headers["Cache-Control"] == "no-store"
    assert PRIVATE_PATH not in response.text and TOKEN not in response.text
    assert "weights_path" not in result["model"]
    assert "/api/v1/research/segment" not in rpc.app.openapi()["paths"]

    prepared = synthetic.backend.requests[0]
    assert prepared.request.hospital_id == prepared.request.patient_id == ""
    assert prepared.request.patient_name == ""
    assert prepared.request.image_type == "ULTRASOUND"
    assert prepared.request.source_type == "DATA_URL"
    assert prepared.request.image_reference == request["image_data_url"]
    assert synthetic.backend.thread_ids[0] != threading.get_ident()
    synthetic.storage.persist.assert_not_called()
    synthetic.normalizer.normalize.assert_not_called()
    synthetic.orchestrator.pipeline.run.assert_called_once()
    rpc.acquire.assert_called_once()

    output = synthetic.outputs[0]
    foreground = output.binary_mask.astype(bool)
    ys, xs = np.nonzero(foreground)
    measurements = result["measurements"]
    assert measurements["foreground_pixels"] == int(foreground.sum())
    assert measurements["foreground_area_px2"] == int(foreground.sum())
    assert measurements["width_px"] == int(xs.max() - xs.min() + 1)
    assert measurements["height_px"] == int(ys.max() - ys.min() + 1)
    assert measurements["mean_foreground_probability"] == float(
        output.probability_map[foreground].mean(dtype=np.float64)
    )
    assert measurements["confidence_calibrated"] is False
    for field in (
        "calibrated_confidence",
        "estimated_size_mm",
        "pixel_spacing_mm",
        "physical_area_mm2",
    ):
        assert field in measurements and measurements[field] is None
    assert sum(region["pixel_count"] for region in result["regions"]) == int(foreground.sum())
    for region in result["regions"]:
        assert "severity" not in region and "confidence" not in region
        assert region["class_name"] == "target_region"
        assert "image quadrant" in region["location"]
        assert region["confidence_calibrated"] is False
        assert region["calibrated_confidence"] is None
        assert region["estimated_size_mm"] is region["physical_area_mm2"] is None
        assert 0.5 <= region["mean_foreground_probability"] <= 1
    mask_bytes = base64.b64decode(result["artifacts"]["mask"]["base64"], validate=True)
    assert hashlib.sha256(mask_bytes).hexdigest() == result["artifacts"]["mask"]["sha256"]
    with Image.open(io.BytesIO(mask_bytes)) as image:
        assert image.size == (80, 48)
        np.testing.assert_array_equal(np.asarray(image), output.binary_mask * 255)
    assert (
        result["artifacts"]["mask"]["raster_sha256"]
        == hashlib.sha256(b"mask-u8-v1:48:80:" + output.binary_mask.tobytes(order="C")).hexdigest()
    )


def test_empty_foreground_has_real_zero_png_failed_quality_and_explicit_nulls(rpc, synthetic):
    synthetic.backend.probability.fill(0.1)
    response = rpc.client.post(PATH, json=image_request(shape=(31, 57))[0], headers=HEADERS)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["original_size"] == {"width": 57, "height": 31}
    assert result["status"] == "failed"
    assert result["quality_gate"]["status"] == "FAIL"
    assert result["regions"] == []
    assert result["measurements"] == {
        "foreground_pixels": 0,
        "foreground_area_px2": 0,
        "width_px": 0,
        "height_px": 0,
        "mean_foreground_probability": None,
        "calibrated_confidence": None,
        "confidence_calibrated": False,
        "estimated_size_mm": None,
        "pixel_spacing_mm": None,
        "physical_area_mm2": None,
    }
    artifact = result["artifacts"]["mask"]
    raw = base64.b64decode(artifact["base64"], validate=True)
    assert artifact["mime_type"] == "image/png"
    assert artifact["sha256"] == hashlib.sha256(raw).hexdigest()
    assert (
        artifact["raster_sha256"]
        == hashlib.sha256(b"mask-u8-v1:31:57:" + bytes(31 * 57)).hexdigest()
    )
    with Image.open(io.BytesIO(raw)) as image:
        assert image.size == (57, 31)
        np.testing.assert_array_equal(np.asarray(image), np.zeros((31, 57), dtype=np.uint8))
    synthetic.storage.persist.assert_not_called()


@pytest.mark.parametrize("gate,status", [("LIMITED", "limited"), ("FAIL", "failed")])
def test_quality_limitation_or_failure_is_not_model_unavailability(
    rpc, synthetic, monkeypatch, gate, status
):
    monkeypatch.setattr(
        synthetic.orchestrator.quality_gate,
        "evaluate",
        Mock(return_value=QualityGateDecision(status=gate, reason="Synthetic quality review")),
    )
    response = rpc.client.post(PATH, json=image_request()[0], headers=HEADERS)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == status
    assert response.json()["quality_gate"]["status"] == gate
    assert response.json()["artifacts"]["mask"]["base64"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("architecture_id", "unet2d_v1"),
        ("device", "cpu"),
        ("dtype", "float16"),
        ("weights_loaded", False),
        ("experiment", "E2"),
        ("seed", 43),
        ("checkpoint_epoch", 30),
        ("routing_mode", "static"),
        ("inference_batch_size", 1),
        ("single_image_policy", None),
        ("checkpoint_sha256", "0" * 64),
        ("bundle_manifest_sha256", "0" * 64),
        ("training_source_sha256", "0" * 64),
        ("training_manifest_sha256", "0" * 64),
        ("min_region_pixels", 16),
        ("input_width", 128),
        ("supported_image_types", ["CT"]),
        ("intended_use", "clinical"),
        ("backend", "mock"),
    ],
)
def test_profile_mismatch_fails_closed_before_predict(rpc, synthetic, field, value):
    synthetic.backend.descriptor = replace(synthetic.backend.descriptor, **{field: value})
    response = rpc.client.post(PATH, json=image_request()[0], headers=HEADERS)
    assert_error(response, 503, "RESEARCH_MODEL_UNAVAILABLE")
    synthetic.orchestrator.pipeline.run.assert_not_called()
    assert not synthetic.backend.requests
    synthetic.storage.persist.assert_not_called()


@pytest.mark.parametrize(
    "stage,field,value",
    [
        ("pipeline", "probability_threshold", 0.51),
        ("assembler", "min_region_pixels", 16),
        ("quality_gate", "pixel_spacing_mm", 0.7),
        ("pipeline", "allow_random_weights", True),
    ],
)
def test_actual_stage_profile_mismatch_is_rejected(rpc, synthetic, stage, field, value):
    component = getattr(synthetic.orchestrator, stage)
    component.settings = component.settings.model_copy(update={field: value})
    response = rpc.client.post(PATH, json=image_request()[0], headers=HEADERS)
    assert_error(response, 503, "RESEARCH_MODEL_UNAVAILABLE")
    assert not synthetic.backend.requests


def test_mps_fallback_configuration_rejected_before_predict(rpc, synthetic, monkeypatch):
    monkeypatch.setenv("PYTORCH_ENABLE_MPS_FALLBACK", "1")
    response = rpc.client.post(PATH, json=image_request()[0], headers=HEADERS)
    assert_error(response, 503, "RESEARCH_MODEL_UNAVAILABLE")
    assert not synthetic.backend.requests


@pytest.mark.parametrize(
    "error", [RuntimeError(PRIVATE_PATH), InferenceUnavailableError("Could not load", PRIVATE_PATH)]
)
def test_backend_exceptions_fail_closed_without_paths_or_artifacts(rpc, synthetic, error):
    synthetic.backend.error = error
    response = rpc.client.post(PATH, json=image_request()[0], headers=HEADERS)
    assert_error(response, 503, "RESEARCH_MODEL_UNAVAILABLE")
    assert "artifacts" not in response.json()
    synthetic.storage.persist.assert_not_called()


def test_backend_initialization_exception_is_sanitized(rpc):
    rpc.acquire.side_effect = RuntimeError(f"{TOKEN}: {PRIVATE_PATH}")
    response = rpc.client.post(PATH, json=image_request()[0], headers=HEADERS)
    assert_error(response, 503, "RESEARCH_MODEL_UNAVAILABLE")
    assert "artifacts" not in response.json()


@pytest.mark.parametrize(
    "corruption",
    [
        "missing_mask",
        "mask_shape",
        "mask_255",
        "mask_dtype",
        "mask_not_bfs",
        "probability_nan",
        "probability_infinite",
        "probability_negative",
        "probability_over_one",
        "probability_shape",
        "probability_dtype",
        "original_geometry",
        "original_rgb",
    ],
)
def test_internal_output_contract_mismatch_has_no_fabricated_artifacts(rpc, synthetic, corruption):
    run = synthetic.run_pipeline

    def corrupt(request):
        output = run(request)
        if corruption == "missing_mask":
            output.binary_mask = None
        elif corruption == "mask_shape":
            output.binary_mask = output.binary_mask.T
        elif corruption == "mask_255":
            output.binary_mask *= 255
        elif corruption == "mask_dtype":
            output.binary_mask = output.binary_mask.astype(np.float32)
        elif corruption == "mask_not_bfs":
            output.binary_mask[0, -1] = 1
        elif corruption.startswith("probability_"):
            if corruption == "probability_shape":
                output.probability_map = output.probability_map.T
            elif corruption == "probability_dtype":
                output.probability_map = output.probability_map.astype(np.float64)
            else:
                value = {
                    "probability_nan": np.nan,
                    "probability_infinite": np.inf,
                    "probability_negative": -0.01,
                    "probability_over_one": 1.01,
                }[corruption]
                output.probability_map[0, 0] = value
        elif corruption == "original_geometry":
            output.loaded_image.width += 1
        else:
            output.loaded_image.preview_rgb = output.loaded_image.preview_rgb[:, ::-1]
        return output

    synthetic.orchestrator.pipeline.run.side_effect = corrupt
    response = rpc.client.post(PATH, json=image_request()[0], headers=HEADERS)
    assert_error(response, 502, "SEGMENTATION_CONTRACT_MISMATCH")
    assert "artifacts" not in response.json()
    synthetic.storage.persist.assert_not_called()


@pytest.mark.parametrize("component", ["encoding", "assembler", "quality_gate"])
def test_postprocessing_or_encoding_exceptions_are_sanitized(
    rpc, synthetic, monkeypatch, component
):
    failure = Mock(side_effect=RuntimeError(f"{PRIVATE_PATH} {TOKEN}"))
    if component == "encoding":
        monkeypatch.setattr(research_service, "encode_research_artifacts", failure)
    elif component == "assembler":
        monkeypatch.setattr(synthetic.orchestrator.assembler, "assemble", failure)
    else:
        monkeypatch.setattr(synthetic.orchestrator.quality_gate, "evaluate", failure)
    response = rpc.client.post(PATH, json=image_request()[0], headers=HEADERS)
    assert_error(response, 502, "SEGMENTATION_CONTRACT_MISMATCH")
    assert "artifacts" not in response.json()
    synthetic.storage.persist.assert_not_called()


def test_empty_mask_with_dishonest_success_gate_is_contract_mismatch(rpc, synthetic, monkeypatch):
    synthetic.backend.probability.fill(0.1)
    monkeypatch.setattr(
        synthetic.orchestrator.quality_gate,
        "evaluate",
        Mock(return_value=QualityGateDecision(status="PASS", reason="Synthetic invalid decision")),
    )
    response = rpc.client.post(PATH, json=image_request()[0], headers=HEADERS)
    assert_error(response, 502, "SEGMENTATION_CONTRACT_MISMATCH")


def test_synthetic_rpc_has_no_torch_or_frozen_model_import_dependency(rpc, synthetic, monkeypatch):
    for module in (
        "torch",
        "app.inference.engines.moe_unet_model",
        "app.inference.engines.torch_unet_engine",
    ):
        monkeypatch.setitem(sys.modules, module, None)
    response = rpc.client.post(PATH, json=image_request()[0], headers=HEADERS)
    assert response.status_code == 200, response.text
    assert response.json()["model"]["weights_loaded"] is True  # Fixture only, not model acceptance.


def test_exact_32_character_service_token_is_configured(rpc, synthetic, monkeypatch):
    token = "a" * 32
    monkeypatch.setenv("SEGMENTATION_RESEARCH_INTERNAL_TOKEN", token)
    response = rpc.client.post(
        PATH, json=image_request()[0], headers={"X-Research-Service-Token": token}
    )
    assert response.status_code == 200, response.text


def test_animated_png_is_rejected_before_backend(rpc):
    buffer = io.BytesIO()
    Image.new("RGB", (8, 9), "black").save(
        buffer,
        format="PNG",
        save_all=True,
        append_images=[Image.new("RGB", (8, 9), "white")],
        duration=100,
    )
    request = {
        "image_data_url": "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()
    }
    response = rpc.client.post(PATH, json=request, headers=HEADERS)
    assert_error(response, 422, "INVALID_RESEARCH_REQUEST")
    rpc.acquire.assert_not_called()


def test_pillow_decompression_bomb_warning_is_rejected_before_backend(rpc, monkeypatch):
    request, _ = image_request()
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 2000)  # 3840 pixels triggers Pillow's warning.
    response = rpc.client.post(PATH, json=request, headers=HEADERS)
    assert_error(response, 422, "INVALID_RESEARCH_REQUEST")
    rpc.acquire.assert_not_called()


def test_rpc_png_uses_inclusive_threshold_four_connected_bfs64_and_global_extent(rpc, synthetic):
    probability = synthetic.backend.probability
    probability.fill(0.1)
    probability[:7, :9] = 0.9  # 63 pixels, removed, even with diagonal adjacency below.
    probability[7:15, 9:17] = 0.5  # Exactly 64, inclusive threshold, retained.
    probability[20:25, 30:43] = 0.8  # 65 pixels, retained.
    probability[40:48, 50:58] = np.nextafter(np.float32(0.5), np.float32(0.0))
    expected = np.zeros((256, 256), dtype=np.uint8)
    expected[7:15, 9:17] = 1
    expected[20:25, 30:43] = 1
    response = rpc.client.post(PATH, json=image_request(shape=(256, 256))[0], headers=HEADERS)
    assert response.status_code == 200, response.text
    result = response.json()
    measurements = result["measurements"]
    assert measurements["foreground_pixels"] == measurements["foreground_area_px2"] == 129
    assert measurements["width_px"] == 34
    assert measurements["height_px"] == 18
    assert measurements["mean_foreground_probability"] == float(
        probability[expected.astype(bool)].mean(dtype=np.float64)
    )
    assert sorted(region["pixel_count"] for region in result["regions"]) == [64, 65]
    raw = base64.b64decode(result["artifacts"]["mask"]["base64"], validate=True)
    with Image.open(io.BytesIO(raw)) as image:
        np.testing.assert_array_equal(np.asarray(image), expected * 255)


def test_backend_identity_change_during_inference_is_model_unavailability(rpc, synthetic):
    def change_identity(request):
        output = synthetic.run_pipeline(request)
        synthetic.backend.descriptor = replace(synthetic.backend.descriptor, device="cpu")
        return output

    synthetic.orchestrator.pipeline.run.side_effect = change_identity
    response = rpc.client.post(PATH, json=image_request()[0], headers=HEADERS)
    assert_error(response, 503, "RESEARCH_MODEL_UNAVAILABLE")
    synthetic.storage.persist.assert_not_called()


def test_missing_encoded_artifact_is_contract_mismatch_not_empty_result(
    rpc, synthetic, monkeypatch
):
    monkeypatch.setattr(
        research_service,
        "encode_research_artifacts",
        Mock(return_value={"mask": None, "overlay": None}),
    )
    response = rpc.client.post(PATH, json=image_request()[0], headers=HEADERS)
    assert_error(response, 502, "SEGMENTATION_CONTRACT_MISMATCH")
    assert "artifacts" not in response.json()


@pytest.mark.parametrize("corruption", ["pixel_count", "estimated_size_mm", "severity"])
def test_regions_cannot_invent_foreground_physical_dimensions_or_risk(
    rpc, synthetic, monkeypatch, corruption
):
    assemble = synthetic.orchestrator.assembler.assemble

    def corrupt(output):
        regions = assemble(output)
        value = {
            "pixel_count": regions[0].pixel_count + 1,
            "estimated_size_mm": 0.0,
            "severity": "high",
        }[corruption]
        regions[0] = replace(regions[0], **{corruption: value})
        return regions

    monkeypatch.setattr(synthetic.orchestrator.assembler, "assemble", corrupt)
    response = rpc.client.post(PATH, json=image_request()[0], headers=HEADERS)
    assert_error(response, 502, "SEGMENTATION_CONTRACT_MISMATCH")


@pytest.mark.parametrize("status,reason", [("UNKNOWN", "Invalid gate"), ("PASS", "")])
def test_invalid_quality_decision_is_contract_mismatch(rpc, synthetic, monkeypatch, status, reason):
    monkeypatch.setattr(
        synthetic.orchestrator.quality_gate,
        "evaluate",
        Mock(return_value=QualityGateDecision(status=status, reason=reason)),
    )
    response = rpc.client.post(PATH, json=image_request()[0], headers=HEADERS)
    assert_error(response, 502, "SEGMENTATION_CONTRACT_MISMATCH")
