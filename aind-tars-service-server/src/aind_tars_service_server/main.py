"""Starts and runs a FastAPI Server"""

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.routing import APIRoute
from fastapi_cache import FastAPICache
from fastapi_cache.backends.inmemory import InMemoryBackend
from fastapi_cache.backends.redis import RedisBackend
from httpx import AsyncClient, Timeout

# from redis import asyncio as aioredis  # noqa
from redis.asyncio import from_url  # noqa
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
    """Init cache and add to lifespan of app"""
    # Shared by all requests to TARS so they reuse connections instead of
    # opening new ones for every request. The metadata service waits up to
    # 10 seconds for TARS, so give up before then.
    app.state.tars_client = AsyncClient(timeout=Timeout(8, connect=5))
    if settings.redis_url is not None:
        # Time out instead of hanging if Redis is unreachable, and replace
        # dead connections (e.g., after a Redis restart) instead of failing
        redis = from_url(
            settings.redis_url.unicode_string(),
            socket_timeout=5,
            socket_connect_timeout=5,
            health_check_interval=30,
            retry=Retry(ExponentialBackoff(), 3),
            retry_on_error=[RedisConnectionError, RedisTimeoutError],
        )
        FastAPICache.init(RedisBackend(redis), prefix="fastapi-cache")
    else:
        FastAPICache.init(InMemoryBackend(), prefix="fastapi-cache")
    yield
    await app.state.tars_client.aclose()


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
# Clean up the methods names that is generated in the client code. Set
# them on the router before including it, since some FastAPI versions copy
# the routes into the app and app.routes doesn't list them in others.
for route in router.routes:
    if isinstance(route, APIRoute):
        route.operation_id = route.name
app.include_router(router)
