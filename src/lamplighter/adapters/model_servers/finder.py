"""Looks at the usual ports of this Mac for model servers. Satisfies ModelServers."""

import asyncio
import dataclasses
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import httpx

from lamplighter.adapters.model_servers.answers import (
    llama_cpp_models,
    lm_studio_models,
    ollama_models,
    ollama_thinking,
)
from lamplighter.adapters.model_servers.listener import Listener
from lamplighter.adapters.model_servers.programs import (
    FindLinked,
    FindListener,
    is_kind,
)
from lamplighter.adapters.wire_json import Unreadable, parse_object
from lamplighter.ports import (
    EffortRange,
    FoundModel,
    FoundServer,
    ServerKind,
    ServerState,
)

# Where each app is on a Mac. llama.cpp is a program and not an app you open.
INSTALLED: Mapping[ServerKind, Path] = {
    "ollama": Path("/Applications/Ollama.app"),
    "lm_studio": Path("/Applications/LM Studio.app"),
}
# The port each uses unless it is told another. llama.cpp's was 8080 until
# its version 0.7.0, and many still start it there.
_PORTS: tuple[tuple[ServerKind, int], ...] = (
    ("ollama", 11434),
    ("lm_studio", 1234),
    ("llama_cpp", 9931),
    ("llama_cpp", 8080),
)
_LOOKUP_S = 3.0
_ANSWER_S = 3.0
# Less than that, so the models are listed when some say nothing in time.
_THINKING_S = 1.5
_OK, _LOADING = 200, 503
_REFUSED = (401, 403)


class LocalServers:
    """The model servers you started yourself, found by port and program."""

    def __init__(
        self,
        own_servers: Path,
        installed: Mapping[ServerKind, Path],
        listener: FindListener,
        linked: FindLinked,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """Look with `listener`, and ask LM Studio's command with `linked`.

        `own_servers` is the folder this product's own model servers are
        in. `installed` is where each app is. `transport` is for tests only,
        where it is a made-up server.
        """
        self._own = str(own_servers) + os.sep
        self._installed = installed
        self._listener = listener
        self._linked = linked
        # No proxy, no `.netrc` and no redirect: a question goes to this Mac.
        self._http = httpx.AsyncClient(
            trust_env=False, follow_redirects=False, transport=transport
        )

    async def aclose(self) -> None:
        """Close the HTTP client this adapter built."""
        await self._http.aclose()

    async def look(self) -> tuple[FoundServer, ...]:
        """Give each server there now, then each app that is installed and closed."""
        asked = await asyncio.gather(*[self._at(kind, port) for kind, port in _PORTS])
        found = [server for server in asked if server is not None]
        open_kinds = {server.kind for server in found}
        closed = [
            FoundServer(kind, _address(port), "closed", ())
            for kind, port in _PORTS
            if kind not in open_kinds
            and kind in self._installed
            and self._installed[kind].exists()
        ]
        return (*found, *closed)

    async def _at(self, kind: ServerKind, port: int) -> FoundServer | None:
        listener = await asyncio.to_thread(self._listener, port, _LOOKUP_S)
        if listener is None or not is_kind(kind, listener.program):
            return None
        if listener.program.startswith(self._own):
            return None
        base = _address(port)
        answer = await self._ask(kind, base, listener)
        if isinstance(answer, tuple):
            return FoundServer(kind, base, "ready", answer)
        return FoundServer(kind, base, answer, ())

    async def _ask(
        self, kind: ServerKind, base: str, listener: Listener
    ) -> tuple[FoundModel, ...] | ServerState:
        try:
            async with asyncio.timeout(_ANSWER_S):
                if kind == "ollama":
                    listed = await self._get(f"{base}/api/tags")
                    return await self._with_thinking(base, ollama_models(listed))
                if kind == "llama_cpp":
                    listed = await self._get(f"{base}/v1/models")
                    props = await self._get(f"{base}/props")
                    return llama_cpp_models(
                        # Not known is not taken for this Mac.
                        listed,
                        props,
                        calls_out=listener.calls_out is not False,
                    )
                listed = await self._get(f"{base}/api/v1/models")
            linked = await asyncio.to_thread(self._linked, _LOOKUP_S)
            return lm_studio_models(listed, linked)
        except _OtherAnswer as other:
            return other.state
        except (TimeoutError, httpx.HTTPError, Unreadable):
            return "unreadable"

    async def _with_thinking(
        self, base: str, models: tuple[FoundModel, ...]
    ) -> tuple[FoundModel, ...]:
        # Ollama's list leaves out how hard a model can think, so each one here
        # is asked about by itself. That reads its file and loads nothing.
        ranges = await asyncio.gather(*[self._ollama_range(base, m) for m in models])
        return tuple(
            dataclasses.replace(model, thinking=thinking)
            for model, thinking in zip(models, ranges, strict=True)
        )

    async def _ollama_range(self, base: str, model: FoundModel) -> EffortRange:
        if not model.on_this_mac:
            return EffortRange()
        try:
            asked = self._http.build_request(
                "POST", f"{base}/api/show", json={"model": model.name}, timeout=None
            )
            async with asyncio.timeout(_THINKING_S):
                return ollama_thinking(await self._answer(asked))
        except (_OtherAnswer, Unreadable, TimeoutError, httpx.HTTPError):
            # The model still works without the choice.
            return EffortRange()

    async def _get(self, url: str) -> dict[str, Any]:
        return await self._answer(self._http.build_request("GET", url, timeout=None))

    async def _answer(self, asked: httpx.Request) -> dict[str, Any]:
        answer = await self._http.send(asked)
        if answer.status_code in _REFUSED:
            raise _OtherAnswer("needs_token")
        if answer.status_code == _LOADING:
            raise _OtherAnswer("loading")
        if answer.status_code != _OK:
            raise _OtherAnswer("unreadable")
        return parse_object(answer.content.decode("utf-8", "replace"))


class _OtherAnswer(Exception):
    """A server that answered, and not with its models."""

    def __init__(self, state: ServerState) -> None:
        super().__init__(state)
        self.state: ServerState = state


def _address(port: int) -> str:
    return f"http://127.0.0.1:{port}"
