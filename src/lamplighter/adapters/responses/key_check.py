"""Asks a provider of the Responses API whether it takes a key."""

import httpx

from lamplighter.adapters.key_ask import ask_with_key
from lamplighter.adapters.responses.provider import Provider
from lamplighter.ports import Failure, Secret


class ResponsesKeyCheck:
    """Reads a page of the provider that only a good key opens. Satisfies KeyCheck."""

    def __init__(self, provider: Provider, http: httpx.AsyncClient) -> None:
        """Take the provider to ask, and the HTTP client to ask with."""
        self._provider = provider
        self._http = http

    async def check(self, key: Secret) -> Failure | None:
        """Say whether the provider takes the key."""
        return await ask_with_key(
            self._http,
            f"{self._provider.base_url}/{self._provider.key_page}",
            {"authorization": f"Bearer {key.reveal()}"},
            self._provider.label,
        )
