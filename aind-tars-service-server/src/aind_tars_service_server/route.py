"""Module to handle endpoint responses"""

from asyncio import to_thread
from threading import Lock
from typing import Any, Callable, Dict, List, Optional, Tuple, TypeVar

from azure.core.credentials import AccessToken
from azure.identity import ClientSecretCredential
from fastapi import APIRouter, Query, Request, Response, status
from fastapi_cache.decorator import cache
from fastapi_cache.key_builder import default_key_builder
from starlette.datastructures import State

from aind_tars_service_server.configs import settings
from aind_tars_service_server.handler import SessionHandler
from aind_tars_service_server.models import (
    HealthCheck,
    MoleculeData,
    PrepLotData,
    VirusData,
)

router = APIRouter()

# TARS search matches substrings, so fetch up to this many matches and
# return the exact one first
MATCH_PAGE_SIZE = 50

T = TypeVar("T")


def exact_matches_first(
    records: List[T], query: str, names: Callable[[T], List[Optional[str]]]
) -> List[T]:
    """
    Order records with a name equal to the query first, ignoring case and
    surrounding spaces. Otherwise keep TARS's order.

    Parameters
    ----------
    records : List[T]
    query : str
    names : Callable[[T], List[Optional[str]]]
      Returns the names of a record to compare to the query.

    Returns
    -------
    List[T]

    """
    target = query.strip().casefold()

    def is_exact(record: T) -> bool:
        """Whether one of the record's names equals the query"""
        return any(
            n is not None and n.strip().casefold() == target
            for n in names(record)
        )

    return sorted(records, key=lambda r: not is_exact(r))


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


def get_token(credential: ClientSecretCredential, scope: str) -> AccessToken:
    """
    Get an access token for a scope from the shared credential. This can
    make a blocking HTTP request, so call it from a worker thread.

    Parameters
    ----------
    credential : ClientSecretCredential
      The credential shared by all requests, created in the app lifespan.
    scope : str

    Returns
    -------
    AccessToken

    """
    with _token_lock:
        return credential.get_token(scope)


async def get_access_token(credential: ClientSecretCredential) -> str:
    """
    Get an access token for TARS from the shared credential.

    Parameters
    ----------
    credential : ClientSecretCredential
      The credential shared by all requests, created in the app lifespan.

    Returns
    -------
    str

    """
    # get_token can make a blocking HTTP request, so keep it off the event
    # loop
    access_token = await to_thread(get_token, credential, settings.scope)
    return access_token.token


def key_builder_without_state(
    func: Callable[..., Any],
    namespace: str = "",
    *,
    request: Optional[Request] = None,
    response: Optional[Response] = None,
    args: Tuple[Any, ...],
    kwargs: Dict[str, Any],
) -> str:
    """
    Build the default cache key, leaving out the app state. Its repr holds
    its memory address, so each process would otherwise get its own key.

    Returns
    -------
    str

    """
    return default_key_builder(
        func,
        namespace,
        request=request,
        response=response,
        args=args,
        kwargs={k: v for k, v in kwargs.items() if k != "app_state"},
    )


# Cached for 30 minutes. A cache hit needs neither TARS nor Azure, so
# recently requested records are still served during brief outages.
@cache(expire=1800, key_builder=key_builder_without_state)
async def get_tars_data(
    app_state: State, url: str, params: Dict[str, str], limit: int
) -> List[Dict[str, Any]]:
    """
    Get records from TARS, using the client and credential shared by all
    requests. Call it with keyword arguments, so the cache key is the same.

    Parameters
    ----------
    app_state : State
      The app state holding the shared TARS client and Azure credential.
    url : str
    params : Dict[str, str]
    limit : int

    Returns
    -------
    List[Dict[str, Any]]

    """
    bearer_token = await get_access_token(app_state.credential)
    headers = {
        "Authorization": f"Bearer {bearer_token}",
        "Content-Type": "application/json",
    }
    handler = SessionHandler(client=app_state.tars_client, headers=headers)
    return await handler.get_data(url=url, params=params, limit=limit)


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
    query_params = {
        "pageSize": str(max(page_size, MATCH_PAGE_SIZE)),
        "order": "1",
        "orderBy": "id",
        "searchFields": "lot",
        "search": lot.strip(),
    }
    raw_prep_lot_data = await get_tars_data(
        app_state=request.app.state,
        url=settings.viral_prep_lots_url.unicode_string(),
        params=query_params,
        limit=max(limit, MATCH_PAGE_SIZE) if limit else 0,
    )
    prep_lot_data = exact_matches_first(
        [PrepLotData.model_validate(r) for r in raw_prep_lot_data],
        lot,
        lambda r: [r.lot],
    )
    return prep_lot_data[:limit] if limit else prep_lot_data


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
    query_params = {
        "pageSize": str(max(page_size, MATCH_PAGE_SIZE)),
        "order": "1",
        "orderBy": "id",
        "searchFields": "name",
        "search": name.strip(),
    }
    raw_molecule_data = await get_tars_data(
        app_state=request.app.state,
        url=settings.molecules_url.unicode_string(),
        params=query_params,
        limit=max(limit, MATCH_PAGE_SIZE) if limit else 0,
    )
    # Molecules have no top-level name; TARS matches their aliases
    molecule_data = exact_matches_first(
        [MoleculeData.model_validate(r) for r in raw_molecule_data],
        name,
        lambda r: [a.name for a in r.aliases],
    )
    return molecule_data[:limit] if limit else molecule_data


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
    query_params = {
        "pageSize": str(max(page_size, MATCH_PAGE_SIZE)),
        "order": "1",
        "orderBy": "id",
        "searchFields": "aliases.name",
        "search": name.strip(),
    }
    raw_virus_data = await get_tars_data(
        app_state=request.app.state,
        url=settings.viruses_url.unicode_string(),
        params=query_params,
        limit=max(limit, MATCH_PAGE_SIZE) if limit else 0,
    )
    virus_data = exact_matches_first(
        [VirusData.model_validate(r) for r in raw_virus_data],
        name,
        lambda r: [a.name for a in r.aliases],
    )
    return virus_data[:limit] if limit else virus_data
