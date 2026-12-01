"""Independent, default-off service authentication; never initializes a backend."""

import hmac
import os

from fastapi import Request

from app.core.errors.research import ResearchModelUnavailableError, ResearchUnauthorizedError


def require_research_service_token(request: Request) -> None:
    configured = os.environ.get("SEGMENTATION_RESEARCH_INTERNAL_TOKEN", "")
    if (
        os.environ.get("SEGMENTATION_RESEARCH_ENABLED", "").lower() != "true"
        or len(configured) < 32
        or not configured.strip()
    ):
        raise ResearchModelUnavailableError()

    credentials = request.headers.getlist("X-Research-Service-Token")
    supplied = credentials[0] if len(credentials) == 1 else ""
    if not hmac.compare_digest(supplied.encode("utf-8"), configured.encode("utf-8")):
        raise ResearchUnauthorizedError()
