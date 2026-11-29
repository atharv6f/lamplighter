"""Asks the Phoenix on this Mac whether it is up."""

import asyncio

import httpx

from lamplighter.adapters.loopback_address import local_address
from lamplighter.ports import Failure, FailureKind

HEALTH_S = 2.0
_SOURCE = "HealthCheck/phoenix"
_OK = 200


class PhoenixHealth:
    """The trace store Phoenix, asked whether it answers. Satisfies HealthCheck.

    A `GET` of its address must answer 200 within two seconds. An address
    that is not exactly `http://127.0.0.1:` and a port is never asked, and
    is `fatal`. The client must take no proxy from the environment and
    follow no redirect.
    """

    def __init__(self, setting: str, http: httpx.AsyncClient) -> None:
        """Ask the Phoenix at the address the setting names."""
        self._address = local_address(setting)
        self._http = http

    async def health(self) -> Failure | None:
        """Say whether Phoenix answers its address now."""
        if self._address is None:
            return _failure("fatal", "Phoenix's address is not on this Mac.")
        try:
            answer = await asyncio.wait_for(
                self._http.get(f"{self._address}/"), HEALTH_S
            )
        except TimeoutError:
            return _failure("unavailable", "Phoenix did not answer within 2 seconds.")
        except httpx.HTTPError:
            # The library's own text stays out: it may hold the request.
            return _failure("unavailable", "Phoenix did not answer.")
        if answer.status_code != _OK:
            return _failure(
                "unavailable", f"Phoenix answered with status {answer.status_code}."
            )
        return None


def _failure(kind: FailureKind, message: str) -> Failure:
    return Failure(kind=kind, effect="none", message=message, source=_SOURCE)
