"""Tests for handler module"""

from unittest.mock import AsyncMock, call, patch

import pytest
from httpx import (
    ConnectError,
    HTTPStatusError,
    ReadTimeout,
    Request,
    Response,
)

from aind_tars_service_server.handler import SessionHandler


@pytest.mark.asyncio
class TestSessionHandler:
    """Test SessionHandler"""

    async def test_get_data(self, mock_get_prep_lot_multiple_pages: AsyncMock):
        """Tests get_data method."""
        session_handler = SessionHandler(
            client=mock_get_prep_lot_multiple_pages
        )
        query_params = {
            "pageSize": str(2),
            "order": "1",
            "orderBy": "id",
            "searchFields": "lot",
            "search": "VT321",
        }
        result = await session_handler.get_data(
            url="http://example.com", params=query_params
        )
        assert 2 == len(mock_get_prep_lot_multiple_pages.mock_calls)
        assert len(result) == 3

    async def test_get_data_sends_headers(
        self, mock_get_prep_lot_multiple_pages: AsyncMock
    ):
        """Tests the headers are sent with every page request, so a shared
        client can be used."""
        headers = {"Authorization": "Bearer abc"}
        session_handler = SessionHandler(
            client=mock_get_prep_lot_multiple_pages, headers=headers
        )
        await session_handler.get_data(
            url="http://example.com", params={"pageSize": "2"}
        )
        calls = mock_get_prep_lot_multiple_pages.get.call_args_list
        assert 2 == len(calls)
        assert all(c.kwargs["headers"] == headers for c in calls)

    async def test_get_data_with_limit(
        self, mock_get_prep_lot_multiple_pages: AsyncMock
    ):
        """Tests get_data method when limit is set."""
        session_handler = SessionHandler(
            client=mock_get_prep_lot_multiple_pages
        )
        query_params = {
            "pageSize": str(2),
            "order": "1",
            "orderBy": "id",
            "searchFields": "lot",
            "search": "VT321",
        }
        result = await session_handler.get_data(
            url="http://example.com", params=query_params, limit=1
        )
        assert 1 == len(mock_get_prep_lot_multiple_pages.mock_calls)
        assert len(result) == 1


def tars_response(status_code: int) -> Response:
    """A TARS response with a status code and an empty page of data."""
    return Response(
        status_code,
        json={"morePages": False, "totalCount": 0, "page": 0, "data": []},
        request=Request("GET", "http://example.com"),
    )


@pytest.mark.asyncio
@patch("aind_tars_service_server.handler.sleep")
class TestSessionHandlerRetries:
    """Test SessionHandler retries brief TARS outages"""

    @pytest.mark.parametrize("status_code", [502, 503, 504])
    async def test_retries_gateway_errors(
        self, mock_sleep: AsyncMock, status_code: int
    ):
        """Tests a gateway error is retried and the retry's data returned."""
        client = AsyncMock()
        client.get.side_effect = [
            tars_response(status_code),
            tars_response(200),
        ]
        result = await SessionHandler(client=client).get_data(
            url="http://example.com", params=None
        )
        assert [] == result
        assert 2 == client.get.call_count
        mock_sleep.assert_awaited_once_with(0.5)

    async def test_raises_after_retries(self, mock_sleep: AsyncMock):
        """Tests the error is raised once the retries are used up."""
        client = AsyncMock()
        client.get.side_effect = [tars_response(502)] * 3
        with pytest.raises(HTTPStatusError):
            await SessionHandler(client=client).get_data(
                url="http://example.com", params=None
            )
        assert 3 == client.get.call_count
        assert [call(0.5), call(1.0)] == mock_sleep.await_args_list

    async def test_retries_connect_errors(self, mock_sleep: AsyncMock):
        """Tests a connection error is retried."""
        client = AsyncMock()
        client.get.side_effect = [ConnectError("refused"), tars_response(200)]
        await SessionHandler(client=client).get_data(
            url="http://example.com", params=None
        )
        assert 2 == client.get.call_count

    async def test_raises_connect_error_after_retries(
        self, mock_sleep: AsyncMock
    ):
        """Tests a connection error is raised once the retries are used
        up."""
        client = AsyncMock()
        client.get.side_effect = [ConnectError("refused")] * 3
        with pytest.raises(ConnectError):
            await SessionHandler(client=client).get_data(
                url="http://example.com", params=None
            )
        assert 3 == client.get.call_count

    @pytest.mark.parametrize("status_code", [401, 404, 500])
    async def test_does_not_retry_other_errors(
        self, mock_sleep: AsyncMock, status_code: int
    ):
        """Tests errors a retry wouldn't fix are raised right away."""
        client = AsyncMock()
        client.get.return_value = tars_response(status_code)
        with pytest.raises(HTTPStatusError):
            await SessionHandler(client=client).get_data(
                url="http://example.com", params=None
            )
        assert 1 == client.get.call_count
        mock_sleep.assert_not_awaited()

    async def test_does_not_retry_timeouts(self, mock_sleep: AsyncMock):
        """Tests a timeout is raised right away, since a retry wouldn't fit
        in the caller's time budget."""
        client = AsyncMock()
        client.get.side_effect = ReadTimeout("slow")
        with pytest.raises(ReadTimeout):
            await SessionHandler(client=client).get_data(
                url="http://example.com", params=None
            )
        assert 1 == client.get.call_count


if __name__ == "__main__":
    pytest.main([__file__])
