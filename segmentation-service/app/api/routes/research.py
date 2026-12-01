"""Internal service-token RPC, intentionally absent from the browser/OpenAPI surface."""

from fastapi import APIRouter, Request
from fastapi.exceptions import RequestValidationError, ResponseValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from starlette.exceptions import HTTPException

from app.api.dependencies.research_auth import require_research_service_token
from app.core.errors.research import (
    InvalidResearchRequestError,
    ResearchContractMismatchError,
    ResearchModelUnavailableError,
    ResearchRpcError,
)
from app.schemas.requests.research import ResearchSegmentationRequest
from app.schemas.responses.research import ResearchSegmentationResponse
from app.services.orchestration.research import run_research_segmentation


class PrivateResearchRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def authenticated_handler(request: Request):
            # Authenticate even before JSON/Pydantic parsing, never after a model dependency.
            try:
                require_research_service_token(request)
                response = await handler(request)
            except RequestValidationError:
                response = _error_response(InvalidResearchRequestError())
            except HTTPException as error:
                # FastAPI maps invalid body encodings (e.g. non-UTF JSON) to HTTP 400.
                response = _error_response(
                    InvalidResearchRequestError()
                    if error.status_code in {400, 413, 415, 422}
                    else ResearchModelUnavailableError()
                )
            except ResponseValidationError:
                response = _error_response(ResearchContractMismatchError())
            except ResearchRpcError as error:
                response = _error_response(error)
            except Exception:
                # This route must not reach the legacy handler that exposes exception detail.
                response = _error_response(ResearchModelUnavailableError())
            response.headers["Cache-Control"] = "no-store"
            return response

        return authenticated_handler


def _error_response(error: ResearchRpcError) -> JSONResponse:
    return JSONResponse(
        status_code=error.status_code,
        content={"error_code": error.error_code, "message": error.message, "detail": None},
    )


router = APIRouter(prefix="/research", route_class=PrivateResearchRoute, include_in_schema=False)


@router.post("/segment", response_model=ResearchSegmentationResponse)
def segment_research_image(request: ResearchSegmentationRequest) -> ResearchSegmentationResponse:
    # FastAPI runs this synchronous CPU/model/encoding path in its worker threadpool.
    return run_research_segmentation(request)
