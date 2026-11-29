"""Module to handle endpoint responses"""

from asyncio import to_thread
from functools import lru_cache
from threading import Lock
from typing import List

from azure.core.credentials import AccessToken
from azure.identity import ClientSecretCredential
from fastapi import APIRouter, Query, Request, status

from aind_tars_service_server.configs import settings
from aind_tars_service_server.handler import SessionHandler
from aind_tars_service_server.models import (
    HealthCheck,
    MoleculeData,
    PrepLotData,
    VirusData,
)

router = APIRouter()


@router.get(
    "/healthcheck",
    tags=["healthcheck"],
    summary="Perform a Health Check",
    response_description="Return HTTP Status Code 200 (OK)",
    status_code=status.HTTP_200_OK,
    response_model=HealthCheck,
    operation_id="get_health",
)
async def get_health() -> HealthCheck:
    """
    ## Endpoint to perform a healthcheck on.

    Returns:
        HealthCheck: Returns a JSON response with the health status
    """
    return HealthCheck()


# Held while getting a token, so when a new one is needed, one caller
# requests it and concurrent callers wait for it instead of each requesting
# their own
_token_lock = Lock()


@lru_cache(maxsize=1)
def get_credential() -> ClientSecretCredential:
    """
    Credential shared by all requests. It keeps its access tokens in memory
    and only requests a new one shortly before the current one expires.

    Returns
    -------
    ClientSecretCredential

    """
    return ClientSecretCredential(
        tenant_id=settings.tenant_id,
        client_id=settings.client_id,
        client_secret=settings.client_secret.get_secret_value(),
    )


def get_token(scope: str) -> AccessToken:
    """
    Get an access token for a scope from the shared credential. This can
    make a blocking HTTP request, so call it from a worker thread.

    Parameters
    ----------
    scope : str

    Returns
    -------
    AccessToken

    """
    with _token_lock:
        return get_credential().get_token(scope)


async def get_access_token() -> str:
    """
    Get an access token for TARS from the shared credential.

    Returns
    -------
    str

    """
    # get_token can make a blocking HTTP request, so keep it off the event
    # loop
    access_token = await to_thread(get_token, settings.scope)
    return access_token.token


@router.get(
    "/viral_prep_lots",
    response_model=List[PrepLotData],
    operation_id="get_viral_prep_lots",
)
async def get_viral_prep_lots(
    request: Request,
    lot: str = Query(
        openapi_examples={
            "default": {
                "summary": "A sample prep lot ID",
                "description": "Example prep lot ID for TARS",
                "value": "VT3214g",
            }
        },
    ),
    page_size: int = Query(
        1,
        le=50,
        alias="page_size",
        description="Number of items to return in a single page.",
        openapi_examples={
            "default": {
                "summary": "A sample page size",
                "description": "Example page size for TARS",
                "value": 1,
            }
        },
    ),
    limit: int = Query(
        1,
        alias="limit",
        description="Limit number of items returned. Set to 0 to return all.",
        openapi_examples={
            "default": {
                "summary": "A sample limit",
                "description": "Example limit for TARS",
                "value": 1,
            }
        },
    ),
):
    """
    ## TARS Endpoint to retrieve viral prep lot data.
    Retrieves viral prep lot information from TARS for a prep_lot_id.
    """
    bearer_token = await get_access_token()
    headers = {
        "Authorization": f"Bearer {bearer_token}",
        "Content-Type": "application/json",
    }
    query_params = {
        "pageSize": str(page_size),
        "order": "1",
        "orderBy": "id",
        "searchFields": "lot",
        "search": lot.strip(),
    }
    handler = SessionHandler(
        client=request.app.state.tars_client, headers=headers
    )
    raw_prep_lot_data = await handler.get_data(
        url=settings.viral_prep_lots_url.unicode_string(),
        params=query_params,
        limit=limit,
    )
    prep_lot_data = [PrepLotData.model_validate(r) for r in raw_prep_lot_data]
    return prep_lot_data


@router.get(
    "/molecules",
    response_model=List[MoleculeData],
    operation_id="get_molecules",
)
async def get_molecules(
    request: Request,
    name: str = Query(
        openapi_examples={
            "default": {
                "summary": "A sample molecule name",
                "description": "Example molecule name for TARS",
                "value": "AiP20611",
            }
        },
    ),
    page_size: int = Query(
        1,
        le=50,
        alias="page_size",
        description="Number of items to return in a single page.",
        openapi_examples={
            "default": {
                "summary": "A sample page size",
                "description": "Example page size for TARS",
                "value": 1,
            }
        },
    ),
    limit: int = Query(
        1,
        alias="limit",
        description="Limit number of items returned. Set to 0 to return all.",
        openapi_examples={
            "default": {
                "summary": "A sample limit",
                "description": "Example limit for TARS",
                "value": 1,
            }
        },
    ),
):
    """
    ## TARS Endpoint to molecule data.
    """
    bearer_token = await get_access_token()
    headers = {
        "Authorization": f"Bearer {bearer_token}",
        "Content-Type": "application/json",
    }
    query_params = {
        "pageSize": str(page_size),
        "order": "1",
        "orderBy": "id",
        "searchFields": "name",
        "search": name.strip(),
    }
    handler = SessionHandler(
        client=request.app.state.tars_client, headers=headers
    )
    raw_molecule_data = await handler.get_data(
        url=settings.molecules_url.unicode_string(),
        params=query_params,
        limit=limit,
    )
    molecule_data = [MoleculeData.model_validate(r) for r in raw_molecule_data]
    return molecule_data


@router.get(
    "/viruses",
    response_model=List[VirusData],
    operation_id="get_viruses",
)
async def get_viruses(
    request: Request,
    name: str = Query(
        openapi_examples={
            "default": {
                "summary": "A sample virus name",
                "description": "Example virus name for TARS",
                "value": "VIR300002_PHPeB",
            }
        },
    ),
    page_size: int = Query(
        1,
        le=50,
        alias="page_size",
        description="Number of items to return in a single page.",
        openapi_examples={
            "default": {
                "summary": "A sample page size",
                "description": "Example page size for TARS",
                "value": 1,
            }
        },
    ),
    limit: int = Query(
        1,
        alias="limit",
        description="Limit number of items returned. Set to 0 to return all.",
        openapi_examples={
            "default": {
                "summary": "A sample limit",
                "description": "Example limit for TARS",
                "value": 1,
            }
        },
    ),
):
    """
    ## TARS Endpoint to virus data.
    """
    bearer_token = await get_access_token()
    headers = {
        "Authorization": f"Bearer {bearer_token}",
        "Content-Type": "application/json",
    }
    query_params = {
        "pageSize": str(page_size),
        "order": "1",
        "orderBy": "id",
        "searchFields": "aliases.name",
        "search": name.strip(),
    }
    handler = SessionHandler(
        client=request.app.state.tars_client, headers=headers
    )
    raw_virus_data = await handler.get_data(
        url=settings.viruses_url.unicode_string(),
        params=query_params,
        limit=limit,
    )
    virus_data = [VirusData.model_validate(r) for r in raw_virus_data]
    return virus_data
