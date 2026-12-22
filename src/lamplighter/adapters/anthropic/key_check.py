"""Asks Anthropic whether it takes a key."""

import httpx

from lamplighter.adapters.anthropic.client import API_VERSION
from lamplighter.adapters.key_ask import ask_with_key
from lamplighter.ports import Failure, Secret

_MODELS_URL = "https://api.anthropic.com/v1/models"


class AnthropicKeyCheck:
    """Lists Anthropic's models, which only a good key may. Satisfies KeyCheck."""

    def __init__(self, http: httpx.AsyncClient) -> None:
        """Take the HTTP client to ask with."""
        self._http = http

    async def check(self, key: Secret) -> Failure | None:
        """Say whether Anthropic takes the key."""
        headers = {"x-api-key": key.reveal(), "anthropic-version": API_VERSION}
        return await ask_with_key(self._http, _MODELS_URL, headers, "Anthropic")
