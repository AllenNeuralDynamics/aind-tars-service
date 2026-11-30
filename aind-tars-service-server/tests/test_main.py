"""Module to test main app"""

from unittest.mock import MagicMock, patch

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from httpx import Timeout


class TestMain:
    """Tests app endpoints"""

    @patch("aind_tars_service_server.main.ClientSecretCredential")
    def test_app_creates_shared_clients(self, mock_credential: MagicMock):
        """Tests the shared TARS client and Azure credential are created at
        startup and closed on shutdown."""
        from aind_tars_service_server.main import app

        with TestClient(app):
            tars_client = app.state.tars_client
            assert Timeout(8, connect=5) == tars_client.timeout
            assert not tars_client.is_closed
            assert mock_credential.return_value is app.state.credential
            mock_credential.assert_called_once_with(
                tenant_id="tenant-id",
                client_id="client_id",
                client_secret="client_secret",
            )
            mock_credential.return_value.close.assert_not_called()
        assert tars_client.is_closed
        mock_credential.return_value.close.assert_called_once()

    def test_operation_ids_are_route_names(self, client: TestClient):
        """Tests the OpenAPI operation ids, which the generated clients use
        as method names, are the route function names."""
        from aind_tars_service_server.route import router

        paths = client.get("/openapi.json").json()["paths"]
        operation_ids = {
            op["operationId"]
            for path in paths.values()
            for op in path.values()
        }
        assert operation_ids == {
            r.name for r in router.routes if isinstance(r, APIRoute)
        }


if __name__ == "__main__":
    pytest.main([__file__])
