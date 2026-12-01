from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.dependencies.services import (
    get_segmentation_orchestrator,
    require_legacy_model_profile,
)
from app.schemas.requests.segmentation import BatchSegmentationRequest, SegmentationRequest
from app.schemas.responses.segmentation import BatchSegmentationResponse, SegmentationResponse
from app.services.orchestration.segmentation import SegmentationOrchestrator

router = APIRouter(
    prefix="/segment", tags=["segmentation"], dependencies=[Depends(require_legacy_model_profile)]
)


@router.post("", response_model=SegmentationResponse)
def segment_image(
    request: SegmentationRequest,
    orchestrator: Annotated[SegmentationOrchestrator, Depends(get_segmentation_orchestrator)],
) -> SegmentationResponse:
    """Run segmentation for a single image request."""

    return orchestrator.run(request)


@router.post("/batch", response_model=BatchSegmentationResponse)
def segment_batch(
    request: BatchSegmentationRequest,
    orchestrator: Annotated[SegmentationOrchestrator, Depends(get_segmentation_orchestrator)],
) -> BatchSegmentationResponse:
    """Run segmentation sequentially for a small batch of requests."""

    return orchestrator.run_batch(request)
