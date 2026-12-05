"""Set up fixtures to be used across all test modules."""

import json
import os
from pathlib import Path
from typing import Any, Dict, Generator, List
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from fastapi_cache import FastAPICache
from fastapi_cache.backends.inmemory import InMemoryBackend
from pydantic import RedisDsn

from aind_tars_service_server.configs import settings

RESOURCES_DIR = Path(os.path.dirname(os.path.realpath(__file__))) / "resources"


@pytest.fixture(autouse=True)
def empty_cache() -> None:
    """Start each test with an empty in-memory cache. Its store is shared
    by all instances, so clear it."""
    FastAPICache.init(InMemoryBackend(), prefix="fastapi-cache")
    InMemoryBackend._store.clear()


@pytest.fixture(scope="function")
def mock_get_prep_lot_multiple_pages() -> AsyncMock:
    """Mock responses fetching pages from prep lot"""
    with open(RESOURCES_DIR / "prep_lot_response1.json", "r") as f:
        first_response = json.load(f)
    with open(RESOURCES_DIR / "prep_lot_response2.json", "r") as f:
        second_response = json.load(f)
    mock_async_client = AsyncMock()
    mock_first_response = MagicMock(status_code=200)
    mock_first_response.raise_for_status.return_value = None
    mock_first_response.json.return_value = first_response
    mock_second_response = MagicMock(status_code=200)
    mock_second_response.raise_for_status.return_value = None
    mock_second_response.json.return_value = second_response
    mock_async_client.get.side_effect = [
        mock_first_response,
        mock_second_response,
    ]
    return mock_async_client


@pytest.fixture(scope="session")
def mock_prep_lot_data() -> List[Dict[str, Any]]:
    """Mock fetching prep lot data"""

    with open(RESOURCES_DIR / "prep_lot_response.json", "r") as f:
        response = json.load(f)
    return response["data"]


@pytest.fixture(scope="session")
def mock_virus_data() -> AsyncMock:
    """Mock fetching virus data"""
    with open(RESOURCES_DIR / "virus_response.json", "r") as f:
        response = json.load(f)
    return response["data"]


@pytest.fixture(scope="session")
def mock_molecule_data() -> AsyncMock:
    """Mock fetching molecule data"""
    with open(RESOURCES_DIR / "molecule_response.json", "r") as f:
        response = json.load(f)
    return response["data"]


@pytest.fixture(scope="session")
def client() -> Generator[TestClient, Any, None]:
    """Creating a client for testing purposes."""

    # Import moved to be able to mock cache
    from aind_tars_service_server.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="function")
def client_with_redis() -> Generator[TestClient, Any, None]:
    """Creating a client when settings have a redis_url. Only used to
    verify the lifespan method in main sets up Redis correctly."""
    settings_with_redis = settings.model_copy(
        update={"redis_url": RedisDsn("redis://example.com:1234")}, deep=True
    )
    with (
        patch("aind_tars_service_server.main.settings", settings_with_redis),
        patch(
            "aind_tars_service_server.main.from_url", return_value=AsyncMock()
        ),
        patch("aind_tars_service_server.main.RedisBackend", return_value=None),
    ):
        from aind_tars_service_server.main import app

        with TestClient(app) as c:
            yield c
