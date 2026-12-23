"""Asks a provider of the chat completions format about an account there."""

import asyncio
from typing import Any

import httpx

from lamplighter.adapters.wire_json import (
    Unreadable,
    as_object,
    list_or_empty,
    parse_object,
    whole_or_none,
)
from lamplighter.ports import Failure, FailureKind, OfferedModel, Secret

_WAIT_S = 10.0
# Far more than any provider offers, so a list without an end is not shown.
_MOST_MODELS = 2_000
_LONGEST_ID = 200
# A question no model can answer. A provider looks at the key first, and says
# what is wrong with the rest only to a key it knows. Google looks at the
# model's name before the key, so there is one, of no model. A server that
# runs one model, such as llama.cpp's, answers whatever the name, so the
# question asks for one token, or it would write for a minute.
_NO_QUESTION = '{"model": "no-such-model", "messages": [], "max_tokens": 1}'
# What the provider says of the question once the key is good: an answer, or
# that it is wrong, needs credit, or names no model.
_KEY_IS_GOOD = frozenset({200, 400, 402, 404, 422})
# Google refuses a wrong key with a 400, in these words.
_WRONG_KEY = b"pass a valid API key"
# The names servers have for the size of a model's window: vLLM's, then the
# one OpenRouter and most gateways use.
_WINDOWS = ("max_model_len", "context_length")


class ChatAccount:
    """An account at one address. Satisfies KeyCheck and ModelList."""

    def __init__(self, label: str, address: str, http: httpx.AsyncClient) -> None:
        """Take the provider's name for a person, its address, and the HTTP client."""
        self._label = label
        self._address = address
        self._http = http

    async def check(self, key: Secret) -> Failure | None:
        """Say whether the provider takes the key.

        Many of these providers show their list of models to anyone, so the
        list says nothing of the key, and a question is put instead.
        """
        path = "/chat/completions"
        answer = await self._ask("POST", path, key, _NO_QUESTION)
        if isinstance(answer, Failure):
            return answer
        if _refuses_key(answer):
            return self._refused()
        if answer.status_code in _KEY_IS_GOOD:
            return None
        words = f"{self._label} did not say whether it takes this key."
        return self._failure("unavailable", words)

    async def offered(self, key: Secret) -> tuple[OfferedModel, ...] | Failure:
        """Give the models the account may use."""
        answer = await self._ask("GET", "/models", key, None)
        if isinstance(answer, Failure):
            return answer
        if _refuses_key(answer):
            return self._refused()
        try:
            listed = parse_object(answer.content.decode("utf-8", "replace"))
            rows = [as_object(row) for row in list_or_empty(listed.get("data"))]
        except Unreadable:
            rows = []
        models = _models(rows[:_MOST_MODELS])
        if answer.status_code != 200 or not models:
            words = f"{self._label} gave no list of models."
            return self._failure("unavailable", words)
        return models

    async def _ask(
        self, method: str, path: str, key: Secret, body: str | None
    ) -> httpx.Response | Failure:
        headers = {
            "authorization": f"Bearer {key.reveal()}",
            "content-type": "application/json",
        }
        url = f"{self._address}{path}"
        try:
            # The library's own limit is for each read; this bounds the whole.
            async with asyncio.timeout(_WAIT_S):
                return await self._http.request(
                    method, url, content=body, headers=headers, timeout=None
                )
        except (TimeoutError, httpx.HTTPError, httpx.InvalidURL):
            words = f"{self._label} could not be reached."
            return self._failure("unavailable", words)

    def _refused(self) -> Failure:
        return self._failure("needs_user", f"{self._label} did not accept this key.")

    def _failure(self, kind: FailureKind, message: str) -> Failure:
        source = f"ModelAccount/{self._label}"
        return Failure(kind=kind, effect="none", message=message, source=source)


def _refuses_key(answer: httpx.Response) -> bool:
    return answer.status_code == 401 or _WRONG_KEY in answer.content


def _models(rows: list[dict[str, Any]]) -> tuple[OfferedModel, ...]:
    windows: dict[str, int | None] = {}
    for row in rows:
        name = row.get("id")
        if isinstance(name, str) and 0 < len(name) <= _LONGEST_ID:
            sizes = [whole_or_none(row, field) for field in _WINDOWS]
            windows.setdefault(name, next((size for size in sizes if size), None))
    return tuple(OfferedModel(name, window) for name, window in windows.items())
