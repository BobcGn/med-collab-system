from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import services
from app.core.config.settings import Settings
from app.inference.moe_bundle import ARCHITECTURE
from app.main import create_app


@pytest.mark.parametrize("path,method", [
    ("/api/v1/segment", "POST"), ("/api/v1/segment/batch", "POST"),
    ("/api/v1/models/current", "GET"),
])
def test_moe_cannot_escape_private_rpc_through_legacy_routes(monkeypatch, path, method):
    monkeypatch.setattr(services, "get_settings", lambda: Settings())
    monkeypatch.setattr(services, "effective_model_settings", lambda _: SimpleNamespace(
        bundle_manifest={"architecture": ARCHITECTURE}
    ))
    app = create_app()

    def forbidden_backend():
        raise AssertionError("Legacy route must not initialize the MoE backend")

    app.dependency_overrides[services.get_segmentation_orchestrator] = forbidden_backend
    response = TestClient(app).request(method, path, json={} if method == "POST" else None)
    assert response.status_code == 503
    assert "private research RPC" in response.text
    assert "weights_path" not in response.text
