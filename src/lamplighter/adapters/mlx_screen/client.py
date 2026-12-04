"""The screen that scores prompts on an `mlx_lm.server` on this Mac."""

import asyncio
import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

import httpx

from lamplighter.adapters.mlx_screen.answer import LISTED, read_answer
from lamplighter.adapters.mlx_screen.owner import WantedServer, matches, runs_from
from lamplighter.ports import (
    MOST_PROMPT_BYTES,
    Clock,
    Failure,
    FailureKind,
    JsonValue,
    WindowScore,
)

# Gives the command line of the program listening on 127.0.0.1 at a port,
# or None, within the seconds given.
type PortOwner = Callable[[int, float], str | None]

_SOURCE = "Screen/mlx_screen"
_PATH = "/v1/completions"
# The HealthCheck port's bound on one answer.
_HEALTH_SECONDS = 2.0
# The most one owner check of one port may take.
_OWNER_SECONDS = 1.0
_NETWORK_PROBLEMS = (TimeoutError, httpx.RequestError)


@dataclass(frozen=True, slots=True)
class ScreenServerSpec:
    """Which screen server a screen sends to, and how.

    `screen_home` is the screen's folder, with `~` written out, under which
    `bases/<weights_sha256>` and `adapters/<adapter_sha256>/adapter` lie.
    `server_dir` is the folder the server's program is installed in.
    `adapter_sha256` is None for the base alone. `ports` are looked at in
    this order, after the one that matched last.
    """

    screen_home: str
    server_dir: str
    weights_sha256: str
    adapter_sha256: str | None
    yes_token_id: int
    concurrency: int
    ports: tuple[int, ...]


class MlxScreen:
    """A trained screen on `mlx_lm.server`, found by its command line.

    Satisfies Screen and HealthCheck. Its HTTP client reads no proxy from
    the environment, follows no redirect, and sends only to 127.0.0.1, so
    no window leaves this Mac.
    """

    def __init__(
        self,
        spec: ScreenServerSpec,
        port_owner: PortOwner,
        clock: Clock,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """Take which server to send to, how to find a port's owner, and the clock.

        `transport` is for tests only, where it is a made-up server.
        """
        home = os.path.normpath(spec.screen_home)
        adapter = spec.adapter_sha256
        self._wanted = WantedServer(
            server_dir=os.path.normpath(spec.server_dir),
            base=f"{home}/bases/{spec.weights_sha256}",
            adapter=None if adapter is None else f"{home}/adapters/{adapter}/adapter",
        )
        self._spec = spec
        self._port_owner = port_owner
        self._clock = clock
        self._last_port = spec.ports[0]
        self._http = httpx.AsyncClient(
            trust_env=False, follow_redirects=False, transport=transport
        )

    async def aclose(self) -> None:
        """Close the HTTP client this adapter built."""
        await self._http.aclose()

    async def score(
        self, prompts: tuple[str, ...], deadline_ms: int
    ) -> tuple[WindowScore | Failure, ...] | Failure:
        """Find the server for this base and adapter, then score each prompt on it."""
        if not prompts:
            return _failure("invalid_input", "empty", "No prompt was given.")
        deadline = self._clock.monotonic() + deadline_ms / 1000
        port = await self._find_port(deadline)
        if isinstance(port, Failure):
            return port
        return await self._score_on(port, prompts, deadline)

    async def health(self) -> Failure | None:
        """Say whether this adapter's server is up, and no stranger holds a port."""
        try:
            return await asyncio.wait_for(self._health_checks(), _HEALTH_SECONDS)
        except TimeoutError:
            return _failure("unavailable", "deadline", "No answer within two seconds.")

    async def _find_port(self, deadline: float) -> int | Failure:
        # The port that matched last time first, then the others in order.
        ports = self._spec.ports
        order = [self._last_port, *(port for port in ports if port != self._last_port)]
        for port in order:
            left = deadline - self._clock.monotonic()
            if left <= 0:
                return _failure("unavailable", "deadline", "No answer by the deadline.")
            # An owner check that runs past its time gives None, so a port
            # whose check was too slow counts as one with no server.
            owner = await self._owner(port, min(_OWNER_SECONDS, left))
            if owner is not None and matches(owner, self._wanted):
                self._last_port = port
                return port
        if deadline - self._clock.monotonic() <= 0:
            return _failure("unavailable", "deadline", "No answer by the deadline.")
        return _failure(
            "unavailable",
            "no_server_for_adapter",
            "No screen server on this Mac runs this base and adapter.",
        )

    async def _owner(self, port: int, seconds: float) -> str | None:
        return await asyncio.to_thread(self._port_owner, port, seconds)

    async def _score_on(
        self, port: int, prompts: tuple[str, ...], deadline: float
    ) -> tuple[WindowScore | Failure, ...]:
        # At most `concurrency` requests at once, started in the order given.
        gate = asyncio.Semaphore(self._spec.concurrency)
        url = f"http://127.0.0.1:{port}{_PATH}"
        tasks = [
            asyncio.ensure_future(self._one(gate, url, prompt)) for prompt in prompts
        ]
        left = max(0.0, deadline - self._clock.monotonic())
        try:
            await asyncio.wait(tasks, timeout=left)
            answers = tuple(_answer_of(task) for task in tasks)
        finally:
            # A request still open at the deadline, or when a stop cancels
            # the move, is cancelled with its task.
            for task in tasks:
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        return answers

    async def _one(
        self, gate: asyncio.Semaphore, url: str, prompt: str
    ) -> WindowScore | Failure:
        if len(prompt.encode("utf-8")) > MOST_PROMPT_BYTES:
            return _failure("invalid_input", "too_large", "The prompt is too long.")
        async with gate:
            # No `model` field: mlx_lm.server serves a request that names a
            # model by loading that model without the adapter, with no error.
            body: dict[str, JsonValue] = {
                "prompt": prompt,
                "max_tokens": 1,
                "temperature": 0,
                "logprobs": True,
                "top_logprobs": LISTED,
            }
            try:
                response = await self._http.post(url, json=body, timeout=None)
            except _NETWORK_PROBLEMS as problem:
                detail = {"transport_message": str(problem)}
                return _failure("unavailable", "transport", "No answer.", detail)
        if response.status_code != 200:
            status = {"status": response.status_code}
            return _failure("unavailable", "status", "The server failed.", status)
        read = read_answer(response.content, self._spec.yes_token_id)
        if isinstance(read, str):
            return _failure("unavailable", "shape", "Unreadable answer.", {"why": read})
        return read

    async def _health_checks(self) -> Failure | None:
        owners = [
            (port, await self._owner(port, _HEALTH_SECONDS / 4))
            for port in self._spec.ports
        ]
        stranger = _stranger(owners, self._wanted.server_dir)
        if stranger is not None:
            return stranger
        for port, owner in owners:
            if owner is not None and matches(owner, self._wanted):
                return await self._up(port)
        return _failure(
            "unavailable",
            "no_server_for_adapter",
            "No screen server on this Mac runs this base and adapter.",
        )

    async def _up(self, port: int) -> Failure | None:
        try:
            response = await self._http.get(
                f"http://127.0.0.1:{port}/health", timeout=None
            )
        except httpx.RequestError as problem:
            detail = {"transport_message": str(problem)}
            return _failure("unavailable", "transport", "No answer.", detail)
        if response.status_code != 200:
            status = {"status": response.status_code}
            return _failure("unavailable", "status", "The server failed.", status)
        return None


def _stranger(
    owners: Sequence[tuple[int, str | None]], server_dir: str
) -> Failure | None:
    # A program outside the server's folder on a screen port is something
    # other than a screen server. A screen server with another adapter is
    # normal: a rollout's candidate and the bench's sides hold their own.
    for port, owner in owners:
        program = owner.split()[0] if owner and owner.split() else None
        if program is not None and not runs_from(program, server_dir):
            detail = {"port": port, "program": program}
            return _failure("fatal", "stranger", "A screen port is held.", detail)
    return None


def _answer_of(task: "asyncio.Future[WindowScore | Failure]") -> WindowScore | Failure:
    if not task.done():
        return _failure("unavailable", "deadline", "No answer by the deadline.")
    return task.result()


def _failure(
    kind: FailureKind,
    reason: str,
    message: str,
    detail: Mapping[str, JsonValue] | None = None,
) -> Failure:
    return Failure(
        kind=kind,
        effect="none",
        message=message,
        source=_SOURCE,
        detail={"reason": reason, **(detail or {})},
    )
