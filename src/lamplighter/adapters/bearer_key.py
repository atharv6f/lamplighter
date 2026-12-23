"""Signs each request to a provider with the key held for it now."""

from collections.abc import Callable, Generator

import httpx

from lamplighter.ports import Secret


class BearerKey(httpx.Auth):
    """Sets the key on each request as it is sent, so no header store holds it.

    The key is asked for at each request, so a new one is used at once. A
    request sent with none is refused by the provider as unauthorised.
    """

    def __init__(self, key: Callable[[], Secret | None]) -> None:
        """Take what gives the key now."""
        self._key = key

    def auth_flow(
        self, request: httpx.Request
    ) -> Generator[httpx.Request, httpx.Response]:
        """Put the key on the request, when there is one."""
        key = self._key()
        if key is not None:
            request.headers["authorization"] = f"Bearer {key.reveal()}"
        yield request
