"""Starts one reader's network, guard and browser, in order, and closes what it made.

Whatever a start made is closed again when a later step fails or the start
is cancelled, so no network, guard or half-started browser is left behind.
"""

import asyncio
import contextlib
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from lamplighter.adapters.browser.docker_runner import DockerRunner
from lamplighter.adapters.browser.leftovers import Kind, Leftovers, removal
from lamplighter.adapters.browser.run_lines import (
    EGRESS_NETWORK,
    SHARED_LABEL,
    ContainerNames,
    Fixture,
    Live,
    browser_argv,
    guard_argv,
)
from lamplighter.adapters.browser.settings import BrowserSettings
from lamplighter.adapters.mcp_session import McpSession
from lamplighter.adapters.mcp_stdio import StdioTransport
from lamplighter.adapters.mcp_wire import SessionFailure
from lamplighter.ports import Clock, Failure

SOURCE = "browser"
NO_DOCKER = "Docker is not running, so the browser cannot start."
NO_IMAGE = "The browser's image is not on this Mac. Run lamplighter browser pull."
NO_TOOLS = "The browser image does not offer the tools this harness uses."
# The tools this harness calls, each with the arguments it gives.
NEEDED_TOOLS: dict[str, frozenset[str]] = {
    "browser_navigate": frozenset({"url"}),
    "browser_navigate_back": frozenset(),
    "browser_snapshot": frozenset(),
    "browser_find": frozenset({"text"}),
    "browser_type": frozenset({"target", "element", "text"}),
    "browser_click": frozenset({"target", "element"}),
    "browser_handle_dialog": frozenset({"accept"}),
    "browser_file_upload": frozenset({"paths"}),
    "browser_tabs": frozenset({"action", "index"}),
    "browser_run_code_unsafe": frozenset({"code"}),
}
_LISTENING_SECONDS = 10.0
_CLOSE_WAIT_SECONDS = 5.0
_LIST_TOOLS_SECONDS = 20.0

_log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class StartPlan:
    """What one start is given: the settings, the mode, the names and the files."""

    settings: BrowserSettings
    mode: Live | Fixture
    names: ContainerNames
    tied_to: tuple[str, ...]
    guard_path: Path
    seccomp_path: Path
    client_version: str


@dataclass
class Made:
    """What a start may have made so far, so a close removes exactly that.

    `network`, `guard` and `browser` are each set before the command that
    makes the thing runs. A command that a cancel or its time limit kills
    may still be carried out by Docker, and a removal of what was never
    made succeeds. `guard_process` and `session` are the guard's client
    and the browser's session, once they exist.
    """

    names: ContainerNames
    network: bool = False
    guard: bool = False
    browser: bool = False
    guard_process: asyncio.subprocess.Process | None = None
    session: McpSession | None = None


@dataclass(frozen=True, slots=True)
class Reader:
    """A started reader: what was made, its open session and the guard's output.

    The guard's standard output gives one JSON line for each decision,
    after its first, `listening`, which the start has already read.
    """

    made: Made
    session: McpSession
    guard_lines: asyncio.StreamReader


type _Step = Callable[[StartPlan, DockerRunner, Clock, Made], Awaitable[str | None]]


async def start(
    plan: StartPlan, docker: DockerRunner, leftovers: Leftovers, clock: Clock
) -> Reader | Failure:
    """Run the steps of a start in order, and give the reader or why it failed.

    A failed step closes what was made and gives `Failure` `unavailable`.
    A cancel runs the same close, shielded, and then goes on up.
    """
    made = Made(plan.names)
    try:
        why = await _steps(plan, docker, leftovers, clock, made)
    except asyncio.CancelledError:
        await asyncio.shield(close_made(made, docker, leftovers, clock))
        raise
    if why is not None:
        await asyncio.shield(close_made(made, docker, leftovers, clock))
        return Failure(kind="unavailable", effect="none", message=why, source=SOURCE)
    guard = made.guard_process
    if made.session is None or guard is None or guard.stdout is None:
        raise ValueError("a start that gave no failure made a session and a guard")
    return Reader(made, made.session, guard.stdout)


async def close_made(
    made: Made, docker: DockerRunner, leftovers: Leftovers, clock: Clock
) -> None:
    """Close the session and the guard's input, then remove the containers and network.

    Every step runs, whatever the one before it gave. A removal that fails
    goes on `leftovers`, and the harness log gets `browser_leftover`.
    """
    waits: list[asyncio.Future[Any]] = []
    if made.session is not None:
        waits.append(asyncio.ensure_future(made.session.close()))
    guard = made.guard_process
    if guard is not None:
        _close_input(guard)
        waits.append(asyncio.ensure_future(guard.wait()))
    await _within(waits, _CLOSE_WAIT_SECONDS, clock)
    for kind, name in _things(made):
        result = await docker.run(removal(kind, name))
        if not result.ok:
            leftovers.add(kind, name)
            _log.warning("browser_leftover %s %s exit %s", kind, name, result.exit_code)
    if guard is not None and guard.returncode is None:
        # Its container is gone, so the client has nothing to wait for.
        with contextlib.suppress(ProcessLookupError):
            guard.kill()


async def _steps(
    plan: StartPlan,
    docker: DockerRunner,
    leftovers: Leftovers,
    clock: Clock,
    made: Made,
) -> str | None:
    await leftovers.retry(docker)
    steps: tuple[_Step, ...] = (
        _docker_running,
        _images_here,
        _network,
        _egress,
        _guard,
        _guard_outside,
        _browser,
        _tools,
    )
    for step in steps:
        why = await step(plan, docker, clock, made)
        if why is not None:
            return why
    return None


async def _docker_running(
    plan: StartPlan, docker: DockerRunner, clock: Clock, made: Made
) -> str | None:
    found = await docker.run(["version", "--format", "{{.Server.Version}}"])
    return None if found.ok and found.output.strip() else NO_DOCKER


async def _images_here(
    plan: StartPlan, docker: DockerRunner, clock: Clock, made: Made
) -> str | None:
    images = [plan.settings.guard_image, plan.settings.image]
    found = await docker.run(["image", "inspect", "--format", "{{.Id}}", *images])
    return None if found.ok else NO_IMAGE


async def _network(
    plan: StartPlan, docker: DockerRunner, clock: Clock, made: Made
) -> str | None:
    words = ["network", "create", "--internal", *plan.tied_to, plan.names.network]
    # Marked before the create, because a create that is killed by a cancel
    # or its time limit may still be carried out by the daemon. Removing a
    # network that was never made succeeds.
    made.network = True
    if not (await docker.run(words)).ok:
        return "The reader's network could not be made."
    return None


async def _egress(
    plan: StartPlan, docker: DockerRunner, clock: Clock, made: Made
) -> str | None:
    if not isinstance(plan.mode, Live):
        return None
    if (await docker.run(["network", "inspect", EGRESS_NETWORK])).ok:
        return None
    await docker.run(["network", "create", "--label", SHARED_LABEL, EGRESS_NETWORK])
    # Another process may have made it in the meantime, so it is looked for
    # again rather than taken from the create's answer.
    if (await docker.run(["network", "inspect", EGRESS_NETWORK])).ok:
        return None
    return "The browser's outside network could not be made."


async def _guard(
    plan: StartPlan, docker: DockerRunner, clock: Clock, made: Made
) -> str | None:
    argv = guard_argv(
        plan.settings, plan.names, list(plan.tied_to), plan.mode, plan.guard_path
    )
    made.guard = True
    # The run line starts with the settings' `docker`, which the runner
    # runs by its own path.
    made.guard_process = await docker.start(argv[1:])
    if made.guard_process is None:
        return NO_DOCKER
    lines = made.guard_process.stdout
    if lines is None or not await _listening(lines, clock):
        return "The browser's guard did not start."
    return None


async def _guard_outside(
    plan: StartPlan, docker: DockerRunner, clock: Clock, made: Made
) -> str | None:
    if not isinstance(plan.mode, Live):
        return None
    words = ["network", "connect", EGRESS_NETWORK, plan.names.guard]
    if (await docker.run(words)).ok:
        return None
    return "The browser's guard could not reach the outside network."


async def _browser(
    plan: StartPlan, docker: DockerRunner, clock: Clock, made: Made
) -> str | None:
    argv = browser_argv(
        plan.settings, plan.names, list(plan.tied_to), plan.seccomp_path
    )
    made.browser = True
    started = await StdioTransport.start(
        _by_runner(docker, argv), docker.env, docker.env["HOME"]
    )
    if isinstance(started, SessionFailure):
        return "The browser could not be started."
    made.session = McpSession(started, "browser", plan.client_version)
    if await made.session.open() is not None:
        return "The browser did not answer."
    return None


async def _tools(
    plan: StartPlan, docker: DockerRunner, clock: Clock, made: Made
) -> str | None:
    if made.session is None:
        raise ValueError("the tools are listed only once the session is open")
    listed = await made.session.list_tools(_LIST_TOOLS_SECONDS)
    if isinstance(listed, SessionFailure):
        return "The browser did not list its tools."
    offered = {str(tool.get("name")): _arguments(tool) for tool in listed}
    for name, arguments in NEEDED_TOOLS.items():
        if name not in offered or not arguments <= offered[name]:
            return NO_TOOLS
    return None


def _arguments(tool: dict[str, Any]) -> frozenset[str]:
    schema: object = tool.get("inputSchema")
    if not isinstance(schema, dict):
        return frozenset()
    properties: object = cast(dict[str, Any], schema).get("properties")
    if not isinstance(properties, dict):
        return frozenset()
    return frozenset(str(name) for name in cast(dict[str, Any], properties))


async def _listening(lines: asyncio.StreamReader, clock: Clock) -> bool:
    first = asyncio.ensure_future(lines.readline())
    timer = asyncio.ensure_future(clock.sleep(_LISTENING_SECONDS))
    try:
        await asyncio.wait({first, timer}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        first.cancel()
        timer.cancel()
    if first.cancelled() or not first.done():
        return False
    try:
        said: object = json.loads(first.result())
    except ValueError:
        return False
    if not isinstance(said, dict):
        return False
    return cast(dict[str, Any], said).get("event") == "listening"


async def _within(
    waits: list[asyncio.Future[Any]], seconds: float, clock: Clock
) -> None:
    if not waits:
        return
    # One limit for all of them together. A wait cut short goes on by
    # itself; what it waited for is removed next.
    every = asyncio.ensure_future(asyncio.wait(waits))
    timer = asyncio.ensure_future(clock.sleep(seconds))
    try:
        await asyncio.wait({every, timer}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        every.cancel()
        timer.cancel()


def _by_runner(docker: DockerRunner, argv: list[str]) -> list[str]:
    # A run line starts with the settings' `docker`, which is the runner's
    # too; the runner's is used, so every command of a start runs the same
    # program with the same environment.
    return [docker.docker, *argv[1:]]


def _close_input(process: asyncio.subprocess.Process) -> None:
    if process.stdin is not None and not process.stdin.is_closing():
        process.stdin.close()


def _things(made: Made) -> list[tuple[Kind, str]]:
    things: list[tuple[Kind, str]] = []
    if made.browser:
        things.append(("container", made.names.browser))
    if made.guard:
        things.append(("container", made.names.guard))
    if made.network:
        things.append(("network", made.names.network))
    return things
