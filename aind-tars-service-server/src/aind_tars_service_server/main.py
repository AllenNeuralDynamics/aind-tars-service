"""Starts and runs a FastAPI Server"""

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from azure.identity import ClientSecretCredential
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from httpx import AsyncClient, Timeout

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
