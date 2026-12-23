"""Gives a trial its task's made-up connector servers, checked as your own files are.

A task that uses connectors has `connectors/<service>.json` in its folder,
outside `environment/`, so the data never reaches the container. Each
service's mapping file is its example file's rows behind a `[server]` that
runs the bench's made-up server, and its approved tools are the ones that
server lists. The file still passes all four checks, so a trial's rows are
held as yours would be.
"""

import dataclasses
import hashlib
import json
import shutil
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from lamplighter.app.connector_approval import approved
from lamplighter.app.connector_file import FileLimits, read_mapping
from lamplighter.ports import ConnectorServer, JsonObject, StdioServer, ToolProvider

# The real GitHub server runs on your Mac and speaks the older revision, so
# its made-up one does too, and the bench runs both paths of the session.
_LEGACY = frozenset({"github"})
_EMPTY_STATE: dict[str, object] = {"calls": [], "items": {}}


@dataclass(frozen=True, slots=True)
class BenchFakes:
    """Where the made-up servers are, and the Python that runs them.

    `folder` holds `fake_server.py` and a folder for each service with its
    `tools.json`. `examples` holds each service's own mapping file, whose sets
    and rows its made-up server is given.
    """

    python: str
    folder: Path
    examples: Path

    @property
    def script(self) -> Path:
        """The made-up server's own file."""
        return self.folder / "fake_server.py"


@dataclass(frozen=True)
class TrialLinks:
    """The made-up servers of one trial, as the run's tools reach them.

    `ready` opens each server's session and checks its live tools, and
    gives the words of the first that fails, or None. `close` ends every
    server's process.
    """

    tools: ToolProvider
    ready: Callable[[], Awaitable[str | None]]
    close: Callable[[], Awaitable[None]]


def state_path(harness: Path, service: str) -> Path:
    """Give the file a service's made-up server keeps its calls and changes in."""
    return harness / "connectors" / f"{service}.json"


def trial_servers(
    fakes: BenchFakes, task_folder: Path, harness: Path, output_cap_chars: int
) -> tuple[ConnectorServer, ...] | str:
    """Set up each service of the task in `harness`, and give its checked server.

    Gives the line that refuses a service's file, which is the bench's own
    fault. A task with no `connectors` folder has no servers.
    """
    data = task_folder / "connectors"
    services = sorted(found.stem for found in data.glob("*.json"))
    if not services:
        return ()
    (harness / "connectors").mkdir()
    limits = FileLimits(output_cap_chars, fakes.python, str(fakes.script))
    servers: list[ConnectorServer] = []
    for service in services:
        server = _server(fakes, service, limits)
        if isinstance(server, str):
            return server
        servers.append(_with_files(server, data / f"{service}.json", harness))
    return tuple(servers)


def bench_file(fakes: BenchFakes, service: str) -> bytes:
    """Give the service's mapping file: the example's rows, on the made-up server."""
    example = (fakes.examples / f"{service}.toml").read_text(encoding="utf-8")
    # Everything from the first set on is the example's own sets and rows.
    rows = example[example.index("\n[[set]]") + 1 :]
    revision = "legacy" if service in _LEGACY else "modern"
    command = [
        fakes.python,
        str(fakes.script),
        "--service",
        service,
        "--tools",
        str(fakes.folder / service / "tools.json"),
        "--revision",
        revision,
    ]
    digest = hashlib.sha256(fakes.script.read_bytes()).hexdigest()
    # A JSON string is a TOML basic string, for the path of any folder, as
    # long as each character past ASCII is written as it is: escaped, one
    # past the first plane would be two halves of a pair, which TOML refuses.
    server = (
        "v = 1\n\n[server]\n"
        'transport = "stdio"\n'
        f"command = {json.dumps(command, ensure_ascii=False)}\n"
        f'command_sha256 = "{digest}"\n\n'
        '[server.sign_in]\nkind = "none"\n\n'
    )
    return (server + rows).encode("utf-8")


def _server(
    fakes: BenchFakes, service: str, limits: FileLimits
) -> ConnectorServer | str:
    mapping = read_mapping(service, bench_file(fakes, service), limits)
    if isinstance(mapping, str):
        return mapping
    listed = (fakes.folder / service / "tools.json").read_text(encoding="utf-8")
    tools = cast(list[JsonObject], json.loads(listed))
    return approved(mapping, {cast(str, tool["name"]): tool for tool in tools})


def _with_files(server: ConnectorServer, data: Path, harness: Path) -> ConnectorServer:
    # The copy and the state are the trial's own, in its harness folder,
    # which no command of the run can reach.
    copied = harness / "connectors" / f"{server.name}.data.json"
    shutil.copyfile(data, copied)
    state = state_path(harness, server.name)
    state.write_text(json.dumps(_EMPTY_STATE), encoding="utf-8")
    transport = cast(StdioServer, server.transport)
    env = {**transport.env, "FAKE_DATA": str(copied), "FAKE_STATE": str(state)}
    return dataclasses.replace(
        server, transport=dataclasses.replace(transport, env=env)
    )
