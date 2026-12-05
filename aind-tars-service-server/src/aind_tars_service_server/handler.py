"""Module to retrieve data from TARS using session object"""

import logging
from asyncio import sleep
from copy import deepcopy
from typing import Any, Dict, List, Optional

from httpx import AsyncClient, ConnectError, RemoteProtocolError, Response

# Brief TARS outages return these, or fail before a response arrives.
# Timeouts aren't retried: one already uses most of the caller's budget.
RETRY_STATUS_CODES = {502, 503, 504}
RETRY_DELAYS = (0.5, 1.0)


class SessionHandler:
    """Handle pulling data from Sharepoint lists"""

    def __init__(
        self, client: AsyncClient, headers: Optional[Dict[str, str]] = None
    ):
        """
        Class constructor.
        Parameters
        ----------
        client : AsyncClient
        headers : Optional[Dict[str, str]]
          Sent with each request, e.g., the auth header when the client is
          shared between requests.
        """
        self.client = client
        self.headers = headers

    async def _get(self, url: str, params: Dict[str, Any]) -> Response:
        """
        GET a page from TARS, retrying brief outages. Raises on an error
        response once the retries are used up.

        Parameters
        ----------
        url : str
        params : Dict[str, Any]

        Returns
        -------
        Response

        """
        for delay in (*RETRY_DELAYS, None):
            try:
                response = await self.client.get(
                    url=url, params=params, headers=self.headers
                )
            except (ConnectError, RemoteProtocolError) as e:
                if delay is None:
                    raise
                reason = repr(e)
            else:
                if (
                    delay is None
                    or response.status_code not in RETRY_STATUS_CODES
                ):
                    response.raise_for_status()
                    return response
                reason = f"status {response.status_code}"
            logging.warning(
                f"TARS request to {url} failed ({reason}), retrying in "
                f"{delay}s"
            )
            await sleep(delay)

    async def get_data(
        self, url: str, params: Optional[Dict[str, str]], limit: int = 0
    ) -> List[Dict[str, Any]]:
        """
        Returns data from TARS.

        Parameters
        ----------
        url : str
        params : Dict[str, str] | None
        limit : int
          Limit number of items returned. Set to 0 to return all.

        Returns
        -------
        List[Dict[str, Any]]

        """

        params_copy = {"page": "0"} if params is None else deepcopy(params)
        response = await self._get(url=url, params=params_copy)
        all_data = []
        more_pages = response.json()["morePages"]
        total_count = response.json()["totalCount"]
        page_num = response.json()["page"]
        all_data.extend(response.json()["data"])
        number_of_records = len(all_data)
        max_count = total_count if limit == 0 else min(total_count, limit)
        while more_pages and number_of_records < max_count:
            params_copy["page"] = page_num + 1
            response = await self._get(url=url, params=params_copy)
            more_pages = response.json()["morePages"]
            page_num = response.json()["page"]
            all_data.extend(response.json()["data"])
            number_of_records = len(all_data)
        if limit > 0:
            all_data = all_data[0:limit]
        return all_data
