"""Serve the whole service on a Unix socket, over made-up stores, until stopped.

The app's tests, and the trial app's sweeps, talk to this to meet the
service's own rules instead of the fake's: the real link and workers, as
the service's own tests build them (`tests/service_kit.py`), with a
scripted model that answers each message with its count, and a made-up
Telegram.

    uv run python -m tests.owner_link.serve_real /tmp/ll-real
    uv run python -m tests.owner_link.serve_real /tmp/ll-trial --role trial

The folder must have a short path, since the socket lives in it. It prints
one line with the socket's path once the socket takes connections, and
stops on Ctrl-C or SIGTERM.
"""

import argparse
import asyncio
import dataclasses
import sys
from pathlib import Path

from lamplighter.adapters import (
    AppDiagramLayout,
    CountingIds,
    FakeSecrets,
    FakeSkillSource,
    WordDocuments,
    XlsxWorkbooks,
)
from lamplighter.adapters.in_memory import InMemoryLedger
from lamplighter.adapters.ironcalc_calculator import IronCalcCalculator
from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.app.account_models import HostedClients
from lamplighter.app.bench_settings import ROLLOUT_RULE
from lamplighter.app.code_revision import REPO_ROOT
from lamplighter.app.config import Instance
from lamplighter.app.config_record import config_record
from lamplighter.app.link import LinkWiring, OwnParts
from lamplighter.app.link.bench_book import BenchBook
from lamplighter.app.link.skill_adding import LinkReader
from lamplighter.app.link.wire_artifact_files import WordSource
from lamplighter.app.link.wire_files import FileSource
from lamplighter.app.link.wire_improvement import LoopBuilt, LoopRead, OwnFolder
from lamplighter.app.link.wire_sheets import SheetSource
from lamplighter.app.link.wire_sites import SiteSecrets
from lamplighter.app.link.wiring import WIRES
from lamplighter.app.service import run_service
from lamplighter.core.page_layouts import PageLayouts
from tests.account_kit import no_checks, no_client
from tests.file_readers import FAKE_READERS
from tests.owner_link.own_parts import no_connector_sources, no_try
from tests.service_kit import Served, served
from tests.skill_sources import MADE_UP_SKILL
from tests.waiting_clock import WaitingClock

# The service says which it is in its hello: yours, or the trial copy.
ROLES: dict[str, Instance] = {"service": "main", "trial": "trial"}

READY = "Serving the real service at {path}."
# The service's clock is the tests' own, which moves only when told. It
# is moved on in small steps, in step with real time, so a client sees the
# service at its real pace.
_STEP_S = 0.05


async def _keep_time(clock: WaitingClock) -> None:
    while True:
        await asyncio.sleep(_STEP_S)
        await clock.advance(_STEP_S)


async def _told_when_ready(socket: Path) -> None:
    # The socket file appears once the service's link takes connections.
    while not socket.exists():
        await asyncio.sleep(_STEP_S)
    print(READY.format(path=socket), flush=True)


def _loop(made: Served) -> LoopBuilt:
    # The loop reads the served service's own rollout and configs, and the
    # checkout's settings file, which a read only reads. No try is built.
    def read() -> LoopRead:
        return LoopRead(
            rollout=made.parts.rollout,
            configs=made.parts.configs,
            ledger=None,
            rule_file=REPO_ROOT / ROLLOUT_RULE,
            settings_file=REPO_ROOT / "lamplighter.toml",
            clock=made.clock,
        )

    folder = OwnFolder(made.folder / "own", made.folder / "folder_written")
    return LoopBuilt(read, folder, CountingIds("loop"), no_try)


def _wired_as_main(made: Served) -> Served:
    # Every capability's wire, with stand-ins for what `app/main.py` builds
    # beside the store: the loop, no site, no connector server, an empty
    # bench book, no model provider to ask, and the made-up PDF reader.
    bench = InMemoryLedger()
    # Nobody draws here, so a document with a diagram gives no Word file.
    no_app = PageLayouts(CountingIds("layout"))
    built = OwnParts(
        [
            no_checks(),
            HostedClients(no_client),
            _loop(made),
            SiteSecrets(FakeSecrets({})),
            no_connector_sources(),
            BenchBook(bench),
            FileSource(FAKE_READERS),
            SheetSource(IronCalcCalculator(()), XlsxWorkbooks()),
            WordSource(WordDocuments(), AppDiagramLayout(no_app.measured)),
            LinkReader(FakeSkillSource({}, otherwise=MADE_UP_SKILL)),
        ]
    )
    settings = made.folder / "made-up-settings.toml"
    wiring = LinkWiring(settings, WIRES, built, bench_ledger=bench)
    return dataclasses.replace(
        made, parts=dataclasses.replace(made.parts, wiring=wiring)
    )


def built(folder: Path, role: str) -> Served:
    """Build the service on a store in `folder`, as `role`, before any loop runs.

    Every capability is wired as `main` wires it, since the app's pages
    read them all: a read whose parts are not there stops the service, and
    every request after it fails. The made-up config is what the rollout
    says is in use, so it is stored for the version's reads to find, as a
    promotion would have stored it.
    """
    # The tool folders take no link, and on a Mac /tmp is one, so the
    # folder is named by its real path.
    made = _wired_as_main(served(folder.resolve()))
    stored = asyncio.run(made.parts.configs.put(config_record(made.config)))
    assert isinstance(stored, str), stored
    service = dataclasses.replace(made.config.service, instance=ROLES[role])
    made = dataclasses.replace(
        made, config=dataclasses.replace(made.config, service=service)
    )
    # The service's tools work in folders beside the store, which a test
    # makes for itself. Each starts empty.
    for tool_folder in (made.config.tools.work_dir, made.config.tools.scratch_dir):
        Path(tool_folder).mkdir(mode=0o700, exist_ok=True)
    return made


async def serve(made: Served) -> int:
    """Run the service until a stop signal; give its exit code."""
    socket = Path(made.config.store.dir) / SOCKET_FILE
    clock = asyncio.ensure_future(_keep_time(made.clock))
    ready = asyncio.ensure_future(_told_when_ready(socket))
    try:
        return await run_service(made.config, made.parts)
    finally:
        clock.cancel()
        ready.cancel()


def main(argv: list[str]) -> int:
    """Read the folder, then serve until stopped."""
    parser = argparse.ArgumentParser(prog="serve_real", description=__doc__)
    parser.add_argument("folder", type=Path, help="a new folder with a short path")
    parser.add_argument("--role", choices=sorted(ROLES), default="service")
    args = parser.parse_args(argv)
    # Building the service runs an event loop of its own, so it comes first.
    return asyncio.run(serve(built(args.folder, args.role)))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
