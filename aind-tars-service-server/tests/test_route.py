"""Test routes"""

import asyncio
import time
from typing import Any, Dict, List
from unittest.mock import MagicMock, patch

import pytest
from azure.core.credentials import AccessToken
from fastapi.testclient import TestClient
from httpx import HTTPStatusError, Request, Response
from starlette.datastructures import State

from aind_tars_service_server.route import (
    get_access_token,
    get_tars_data,
    key_builder_without_state,
)


@pytest.mark.asyncio
class TestRoutes:
    """Test responses in route module."""

    async def test_get_health(self, client: TestClient):
        """Tests a good response for healthcheck"""
        response = client.get("/healthcheck")
        assert 200 == response.status_code
        assert "OK" == response.json()["status"]

    async def test_get_access_token_concurrent_calls(self):
        """Tests concurrent calls get tokens from the credential one at a
        time, so a new token is only requested once"""
        in_flight = []
        overlapped = []

        def get_token(*args):
            """Record whether another get_token call was running"""
            overlapped.append(bool(in_flight))
            in_flight.append(1)
            time.sleep(0.001)
            in_flight.pop()
            return AccessToken(token="abc", expires_on=100)

        credential = MagicMock()
        credential.get_token.side_effect = get_token
        tokens = await asyncio.gather(
            *[get_access_token(credential) for _ in range(32)]
        )
        assert ["abc"] * 32 == tokens
        assert 32 == credential.get_token.call_count
        assert not any(overlapped)

    async def test_get_access_token_runs_off_event_loop(self):
        """Tests the blocking token request runs in a worker thread, not
        on the event loop"""
        running_loops = []

        def get_token(*args):
            """Record the event loop running in this thread, if any"""
            try:
                running_loops.append(asyncio.get_running_loop())
            except RuntimeError:
                running_loops.append(None)
            return AccessToken(token="abc", expires_on=100)

        credential = MagicMock()
        credential.get_token.side_effect = get_token
        assert "abc" == await get_access_token(credential)
        assert [None] == running_loops

    async def test_get_access_token(self):
        """Tests get_access_token requests the TARS scope from the
        credential"""
        credential = MagicMock()
        credential.get_token.return_value = AccessToken(
            token="abc", expires_on=100
        )
        token = await get_access_token(credential)
        credential.get_token.assert_called_once_with(
            "http://example.com/scope"
        )
        assert "abc" == token

    @patch("aind_tars_service_server.route.get_access_token")
    @patch("aind_tars_service_server.handler.SessionHandler.get_data")
    async def test_get_viral_prep_lot(
        self,
        mock_get_data: MagicMock,
        mock_get_access_token: MagicMock,
        client: TestClient,
        mock_prep_lot_data: List[Dict[str, Any]],
    ):
        """Tests get_viral_prep_lot route with successful response"""
        mock_get_access_token.return_value = "abc123"
        mock_get_data.return_value = mock_prep_lot_data
        query = {"lot": "VT3214g"}

        response = client.get("/viral_prep_lots", params=query)

        assert 200 == response.status_code
        assert len(response.json()) == 1
        mock_get_access_token.assert_called_once_with(
            client.app.state.credential
        )

    @patch("aind_tars_service_server.route.get_access_token")
    @patch("aind_tars_service_server.handler.SessionHandler.get_data")
    async def test_get_virus(
        self,
        mock_get_data: MagicMock,
        mock_get_access_token: MagicMock,
        client: TestClient,
        mock_virus_data: List[Dict[str, Any]],
    ):
        """Tests get_viral_prep_lot route with successful response"""
        mock_get_access_token.return_value = "abc123"
        mock_get_data.return_value = mock_virus_data
        query = {"name": "VIR300002_PHPeB"}

        response = client.get("/viruses", params=query)

        assert 200 == response.status_code
        assert len(response.json()) == 1
        mock_get_access_token.assert_called_once_with(
            client.app.state.credential
        )

    @patch("aind_tars_service_server.route.get_access_token")
    @patch("aind_tars_service_server.handler.SessionHandler.get_data")
    async def test_get_molecules(
        self,
        mock_get_data: MagicMock,
        mock_get_access_token: MagicMock,
        client: TestClient,
        mock_molecule_data: List[Dict[str, Any]],
    ):
        """Tests get_viral_prep_lot route with successful response"""
        mock_get_access_token.return_value = "abc123"
        mock_get_data.return_value = mock_molecule_data

        query = {"name": "AiP1109"}

        response = client.get("/molecules", params=query)

        assert 200 == response.status_code
        assert len(response.json()) == 1
        mock_get_access_token.assert_called_once_with(
            client.app.state.credential
        )


@pytest.mark.asyncio
@patch("aind_tars_service_server.route.get_access_token")
@patch("aind_tars_service_server.handler.SessionHandler.get_data")
class TestCache:
    """Test TARS responses are cached."""

    async def test_repeated_request_is_cached(
        self,
        mock_get_data: MagicMock,
        mock_get_access_token: MagicMock,
        client: TestClient,
        mock_prep_lot_data: List[Dict[str, Any]],
    ):
        """Tests a repeated request is served from the cache, without
        calling TARS or Azure again, and a different lot isn't."""
        mock_get_access_token.return_value = "abc123"
        mock_get_data.return_value = mock_prep_lot_data

        first = client.get("/viral_prep_lots", params={"lot": "VT3214g"})
        second = client.get("/viral_prep_lots", params={"lot": "VT3214g"})

        assert 200 == second.status_code
        assert first.json() == second.json()
        mock_get_data.assert_called_once()
        mock_get_access_token.assert_called_once()

        client.get("/viral_prep_lots", params={"lot": "VT0000g"})
        assert 2 == mock_get_data.call_count

    async def test_errors_are_not_cached(
        self,
        mock_get_data: MagicMock,
        mock_get_access_token: MagicMock,
        mock_virus_data: List[Dict[str, Any]],
    ):
        """Tests a failed request isn't cached, so the next one asks TARS
        again."""
        mock_get_access_token.return_value = "abc123"
        error = HTTPStatusError(
            "502",
            request=Request("GET", "http://example.com"),
            response=Response(502),
        )
        mock_get_data.side_effect = [error, mock_virus_data]
        kwargs = {
            "app_state": State({"credential": None, "tars_client": None}),
            "url": "http://example.com/api/v1/Viruses",
            "params": {"search": "VIR300002_PHPeB"},
            "limit": 1,
        }

        with pytest.raises(HTTPStatusError):
            await get_tars_data(**kwargs)
        assert mock_virus_data == await get_tars_data(**kwargs)
        assert 2 == mock_get_data.call_count

    async def test_cache_key_ignores_app_state(
        self, mock_get_data: MagicMock, mock_get_access_token: MagicMock
    ):
        """Tests requests from different processes share a cache key, since
        each process has its own app state."""

        def key(app_state: State) -> str:
            """Cache key for one request from an app state."""
            return key_builder_without_state(
                get_tars_data,
                args=(),
                kwargs={
                    "app_state": app_state,
                    "url": "http://example.com",
                    "params": {"search": "VT3214g"},
                    "limit": 1,
                },
            )

        first_state, second_state = State(), State()
        assert key(first_state) == key(second_state)


if __name__ == "__main__":
    pytest.main([__file__])
