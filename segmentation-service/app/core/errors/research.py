"""Sanitized errors for the private research RPC only."""

from app.core.errors.exceptions import SegmentationServiceError


class ResearchRpcError(SegmentationServiceError):
    public_message = "Research segmentation is unavailable"

    def __init__(self) -> None:
        super().__init__(message=self.public_message)


class ResearchModelUnavailableError(ResearchRpcError):
    error_code = "RESEARCH_MODEL_UNAVAILABLE"
    status_code = 503


class ResearchUnauthorizedError(ResearchRpcError):
    error_code = "UNAUTHORIZED"
    status_code = 401
    public_message = "Invalid research service credential"


class InvalidResearchRequestError(ResearchRpcError):
    error_code = "INVALID_RESEARCH_REQUEST"
    status_code = 422
    public_message = "Expected a PNG or JPEG image data URL within the research upload limits"


class ResearchContractMismatchError(ResearchRpcError):
    error_code = "SEGMENTATION_CONTRACT_MISMATCH"
    status_code = 502
    public_message = "Research segmentation returned an invalid result"
