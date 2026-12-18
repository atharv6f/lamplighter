"""Tells Healthchecks.io the service is alive, or that it is not well."""

import asyncio
import re
from collections.abc import Callable

import httpx

from lamplighter.ports import Failure, Secret

PING_NAME = "heartbeat"
# Where every ping goes: the one host a ping URL may name.
PING_HOST = "hc-ping.com"
PING_TIMEOUT_S = 10.0
# One plain part after the host: the check's own key. The form with a
# project's key and a slug is refused, since its secret is not its last part,
# which is the part the scrub looks for.
_FORM = re.compile(r"https://hc-ping\.com/[A-Za-z0-9._~-]+")
_HEADERS = {"User-Agent": "lamplighter"}
_SOURCE = "HeartbeatPing"
_OK = 200


def has_ping_form(url: Secret) -> bool:
    """Say whether the Keychain's value is a Healthchecks.io ping URL.

    Only one plain part after the host is let in, so no value can change
    the host, the query or anything else of the request.
    """
    return _FORM.fullmatch(url.reveal()) is not None


class HeartbeatPing:
    """The ping URL of one check on Healthchecks.io.

    Callers can rely on this:

    - Each ping is one `GET`, with no proxy from the environment, no
      redirect followed, and an answer within 10 seconds.
    - A ping that does not get a 200 gives a `Failure` of kind
      `unavailable`, whose text holds no part of the URL.
    - The URL must have passed `has_ping_form`. It is asked for at each
      ping, so a new one is used at once; with none, a ping gives a
      `Failure` of kind `unavailable`.
    """

    def __init__(
        self,
        url: Callable[[], Secret | None],
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """Ping the URL `url` gives at each ping; a test gives its own `transport`."""
        self._url = url
        self._http = httpx.AsyncClient(
            trust_env=False,
            follow_redirects=False,
            timeout=PING_TIMEOUT_S,
            headers=_HEADERS,
            transport=transport,
        )

    async def ping(self) -> Failure | None:
        """Say the service is alive and well."""
        url = self._url()
        if url is None:
            return _failure("The heartbeat ping has no URL.")
        return await self._get(url.reveal())

    async def ping_fail(self) -> Failure | None:
        """Say the service is alive but not well, so Healthchecks.io alerts you."""
        url = self._url()
        if url is None:
            return _failure("The heartbeat ping has no URL.")
        return await self._get(f"{url.reveal()}/fail")

    async def _get(self, url: str) -> Failure | None:
        try:
            # httpx's timeout is for each phase; this bounds the whole ping.
            answer = await asyncio.wait_for(self._http.get(url), PING_TIMEOUT_S)
        except TimeoutError:
            return _failure("The heartbeat ping got no answer within 10 seconds.")
        except httpx.HTTPError:
            # The library's own text stays out: it holds the URL.
            return _failure("The heartbeat ping did not get through.")
        if answer.status_code != _OK:
            return _failure(
                f"The heartbeat ping was answered with status {answer.status_code}."
            )
        return None


def _failure(message: str) -> Failure:
    return Failure(kind="unavailable", effect="none", message=message, source=_SOURCE)
