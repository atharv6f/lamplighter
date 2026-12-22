"""What the service gives the repositories' calls and the jobs: `[code]` as held now."""

import asyncio
import dataclasses
from pathlib import Path
from typing import Any
from unittest.mock import patch

from lamplighter.adapters.owner_socket_client import OwnerSocketClient
from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.app import service
from lamplighter.app.coding_parts import CodingBuild
from lamplighter.app.job_ticker import JobParts, JobTicker
from lamplighter.app.link import LinkContext, LinkService, LinkWiring
from lamplighter.app.link.wire_repos import RepoParts
from lamplighter.app.link.wiring import WIRES
from lamplighter.ports.owner_records import LinkHelloReturns
from tests.account_kit import no_providers
from tests.owner_link.greeted import HELLO
from tests.service_kit import Served, ended, served, stop_politely, until
from tests.test_coding_jobs import with_code
from tests.test_coding_parts import coding_on


def _parts_given(made: Served) -> RepoParts:
    # The repositories' parts the service's link was built with.
    settings_file = made.folder / "made-up-settings.toml"
    parts = dataclasses.replace(
        made.parts, wiring=LinkWiring(settings_file, WIRES, no_providers())
    )
    contexts: list[LinkContext] = []

    def linked(context: LinkContext, *rest: Any) -> LinkService:
        contexts.append(context)
        return LinkService(context, *rest)

    async def scene() -> int:
        running = asyncio.ensure_future(service.run_service(made.config, parts))
        socket = made.folder / SOCKET_FILE
        await until(socket.exists, "open its socket")
        client = OwnerSocketClient(socket)
        assert isinstance(await client.hello(HELLO), LinkHelloReturns)
        await client.close()
        stop_politely()
        return await ended(running)

    with patch.object(service, "LinkService", linked):
        assert asyncio.run(scene()) == 0
    [context] = contexts
    given = context.own.get(RepoParts)
    assert given.settings_file == settings_file
    return given


def test_a_change_is_held_where_the_coding_sessions_read_it(
    short_tmp: Path, tmp_path: Path
) -> None:
    made = coding_on(served(short_tmp), tmp_path / "copies").served
    coding = made.parts.coding
    assert isinstance(coding, CodingBuild)
    assert _parts_given(made).held is coding.code


def test_with_coding_sessions_off_nothing_is_held(short_tmp: Path) -> None:
    assert _parts_given(served(short_tmp)).held is None


def test_jobs_may_name_the_repositories_coding_sessions_hold_now(
    short_tmp: Path, tmp_path: Path
) -> None:
    made = coding_on(with_code(served(short_tmp), tmp_path), tmp_path / "copies")
    coding = made.served.parts.coding
    config_code = made.served.config.code
    assert isinstance(coding, CodingBuild) and config_code is not None
    given: list[JobParts] = []

    def ticker(parts: JobParts) -> JobTicker:
        given.append(parts)
        return JobTicker(parts)

    async def scene() -> int:
        running = asyncio.ensure_future(
            service.run_service(made.served.config, made.served.parts)
        )
        await until(lambda: bool(given), "build its jobs")
        stop_politely()
        return await ended(running)

    with patch.object(service, "JobTicker", ticker):
        assert asyncio.run(scene()) == 0
    [parts] = given
    before = parts.limits().coding
    assert before is not None and before.repos == ("shop",)
    # The shop taken out while the service runs.
    coding.code.put(dataclasses.replace(config_code, repos=()))
    after = parts.limits().coding
    assert after is not None and after.repos == ()
