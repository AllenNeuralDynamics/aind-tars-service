"""Starts and runs a FastAPI Server"""

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from azure.identity import ClientSecretCredential
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi_cache import FastAPICache
from fastapi_cache.backends.inmemory import InMemoryBackend
from fastapi_cache.backends.redis import RedisBackend
from httpx import AsyncClient, Timeout
from redis.asyncio import from_url
from redis.asyncio.retry import Retry
from redis.backoff import ExponentialBackoff
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError

from aind_tars_service_server import __version__ as service_version
from aind_tars_service_server.configs import settings
from aind_tars_service_server.route import router

# The log level can be set by adding an environment variable before launch.
log_level = os.getenv("LOG_LEVEL", "INFO")
logging.basicConfig(level=log_level)

description = """
## aind-tars-service

Service to pull data from TARS.

"""


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Create the clients shared by all requests and close them on
    shutdown"""
    # Shared by all requests to TARS so they reuse connections instead of
    # opening new ones for every request. The metadata service waits up to
    # 10 seconds for TARS, so give up before then.
    app.state.tars_client = AsyncClient(timeout=Timeout(8, connect=5))
    # Shared by all requests. It keeps its access token in memory and only
    # requests a new one shortly before the current one expires.
    app.state.credential = ClientSecretCredential(
        tenant_id=settings.tenant_id,
        client_id=settings.client_id,
        client_secret=settings.client_secret.get_secret_value(),
    )
    if settings.redis_url is not None:
        # Fail fast if Redis is unreachable (requests then skip the cache),
        # so it can't use up the metadata service's 10-second budget
        redis = from_url(
            settings.redis_url.unicode_string(),
            socket_timeout=1,
            socket_connect_timeout=1,
            health_check_interval=30,
            retry=Retry(ExponentialBackoff(), 1),
            retry_on_error=[RedisConnectionError, RedisTimeoutError],
        )
        FastAPICache.init(RedisBackend(redis), prefix="fastapi-cache")
    else:
        FastAPICache.init(InMemoryBackend(), prefix="fastapi-cache")
    yield
    await app.state.tars_client.aclose()
    app.state.credential.close()


# noinspection PyTypeChecker
app = FastAPI(
    title="aind-tars-service",
    description=description,
    summary="Serves data from TARS.",
    version=service_version,
    lifespan=lifespan,
)

# noinspection PyTypeChecker
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET"],
    allow_headers=["*"],
)
app.include_router(router)
