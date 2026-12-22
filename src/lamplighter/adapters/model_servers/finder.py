"""Looks at the usual ports of this Mac for model servers. Satisfies ModelServers."""

import asyncio
import os
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import httpx

from lamplighter.adapters.model_servers.answers import (
    llama_cpp_models,
    lm_studio_models,
    ollama_models,
)
from lamplighter.adapters.model_servers.listener import Listener
from lamplighter.adapters.wire_json import Unreadable, parse_object
from lamplighter.ports import FoundModel, FoundServer, ServerKind, ServerState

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
_OK, _LOADING = 200, 503
_REFUSED = (401, 403)

type FindListener = Callable[[int, float], Listener | None]
type FindLinked = Callable[[float], Mapping[str, bool] | None]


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
        if listener is None or not _is_kind(kind, listener.program):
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
                    return ollama_models(await self._get(f"{base}/api/tags"))
                if kind == "llama_cpp":
                    listed = await self._get(f"{base}/v1/models")
                    props = await self._get(f"{base}/props")
                    return llama_cpp_models(listed, props, listener.calls_out)
                listed = await self._get(f"{base}/api/v1/models")
            linked = await asyncio.to_thread(self._linked, _LOOKUP_S)
            return lm_studio_models(listed, linked)
        except _OtherAnswer as other:
            return other.state
        except (TimeoutError, httpx.HTTPError, Unreadable):
            return "unreadable"

    async def _get(self, url: str) -> dict[str, Any]:
        answer = await self._http.get(url, timeout=None)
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


def _is_kind(kind: ServerKind, program: str) -> bool:
    if kind == "lm_studio":
        # Its window and its server without a window run from these folders.
        return "/LM Studio.app/" in program or "/.lmstudio/" in program
    name = os.path.basename(program)
    return name == ("ollama" if kind == "ollama" else "llama-server")
