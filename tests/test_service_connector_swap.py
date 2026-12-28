"""In the running service, your connectors built again after a change to one."""

import asyncio
import dataclasses
from collections.abc import Awaitable, Callable, Mapping, Sequence
from pathlib import Path
from unittest.mock import patch

from lamplighter.app.built_configs import BuiltConfigs
from lamplighter.app.chat import Connectors, Tooling
from lamplighter.app.config import Config
from lamplighter.app.config_record import config_record
from lamplighter.app.held_back import HeldBackNotices
from lamplighter.app.job_tools_parts import PageProblem
from lamplighter.app.link import LinkWiring, OwnParts, WireSources
from lamplighter.app.link.update_now import UpdateParts
from lamplighter.app.link.wire_artifacts import wire_artifact_updates
from lamplighter.app.service import RunningService, run_service
from lamplighter.core import GrantedSet
from lamplighter.ports import (
    BlobStore,
    Failure,
    JobStore,
    ToolProvider,
    service_session_id,
)
from tests.service_kit import ended, served, stop_politely, until_in_time
from tests.test_service_jobs import session_events

HELD = "notes is held back: its tools changed since you approved them"


@dataclasses.dataclass(frozen=True)
class _Running:
    """Hands the test the running service, as a capability's wire gets it."""

    service: RunningService


def test_a_change_gives_the_ticker_the_new_connectors_and_drops_each_config_s_tools(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    held_back = HeldBackNotices()
    mail = GrantedSet("mail.read", "Read made-up mail.", ("mail__find",))
    swapped = Connectors((mail,), left_out=("made up",), held_back=held_back)
    swaps: list[None] = []

    async def swap() -> Connectors | None:
        swaps.append(None)
        return swapped

    heard: list[RunningService] = []

    def wire(sources: WireSources) -> _Running:
        assert sources.service is not None
        heard.append(sources.service)
        return _Running(sources.service)

    wiring = LinkWiring(made.folder / "settings.toml", (wire,), OwnParts())
    given: list[Callable[[bool], Mapping[str, Sequence[str]]]] = []

    def job_tools(
        saved: JobStore,
        zone: Callable[[], str | None],
        phone: Callable[[], bool],
        accounts: Callable[[bool], Mapping[str, Sequence[str]]],
        skill_problem: Callable[[str], Awaitable[str | Failure | None]],
        page_problem: PageProblem,
    ) -> ToolProvider:
        given.append(accounts)
        return made.parts.job_tools(
            saved, zone, phone, accounts, skill_problem, page_problem
        )

    parts = dataclasses.replace(
        made.parts, wiring=wiring, swap_connectors=swap, job_tools=job_tools
    )
    forgotten: list[None] = []
    forget = BuiltConfigs[object].forget

    def counted(self: BuiltConfigs[object]) -> None:
        forgotten.append(None)
        forget(self)

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, parts))
        await until_in_time(
            lambda: bool(heard) and heard[0].workers() is not None,
            made.clock,
            "make its workers",
        )
        [service] = heard
        before = service.connectors()
        assert [accounts(False) for accounts in given] == [{}]
        await service.connectors_changed()
        assert service.connectors() is swapped is not before
        # The tool that proposes a job knows the new account at once.
        assert [accounts(False) for accounts in given] == [{"mail": ("mail__find",)}]
        # A server held back on the new links is told as any connector's.
        held_back.say("notes", HELD)
        for _ in range(5):
            await made.clock.advance(1.0)
            await asyncio.sleep(0.002)
        stop_politely()
        return await ended(running)

    with patch.object(BuiltConfigs, "forget", counted):
        assert asyncio.run(scene()) == 0
    assert (len(swaps), len(forgotten)) == (1, 1)
    notices = [
        event.payload["text"]
        for event in session_events(made.folder, service_session_id())
        if event.type == "notice_saved"
    ]
    assert f"{HELD}." in notices


def test_with_no_tools_built_yet_a_change_keeps_the_connectors(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    heard: list[RunningService] = []

    def wire(sources: WireSources) -> _Running:
        assert sources.service is not None
        heard.append(sources.service)
        return _Running(sources.service)

    wiring = LinkWiring(made.folder / "settings.toml", (wire,), OwnParts())
    parts = dataclasses.replace(made.parts, wiring=wiring)

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, parts))
        await until_in_time(lambda: bool(heard), made.clock, "build its link")
        [service] = heard
        before = service.connectors()
        # A test's service has connectors that never change.
        await service.connectors_changed()
        assert service.connectors() is before
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0


def test_the_tools_in_use_are_those_of_the_connectors_as_they_are_now(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    heard: list[RunningService] = []
    built: list[None] = []
    look_ups: list[UpdateParts] = []
    mail = GrantedSet("mail.read", "Read made-up mail.", ("mail__find",))

    def wire(sources: WireSources) -> _Running:
        assert sources.service is not None
        heard.append(sources.service)
        updates = wire_artifact_updates(sources)
        assert updates is not None
        look_ups.append(updates)
        return _Running(sources.service)

    def tooling(config: Config, blobs: BlobStore) -> Tooling:
        built.append(None)
        with_mail = Connectors((mail,)) if len(built) > 1 else Connectors()
        found = made.parts.tooling(config, blobs)
        return dataclasses.replace(found, connectors=with_mail)

    async def swap() -> Connectors | None:
        return Connectors((mail,))

    # The config is in the store, as one in use is, so it can be built again.
    configs = made.parts.configs
    assert isinstance(asyncio.run(configs.put(config_record(made.config))), str)
    wiring = LinkWiring(made.folder / "settings.toml", (wire,), OwnParts())
    parts = dataclasses.replace(
        made.parts, wiring=wiring, tooling=tooling, swap_connectors=swap
    )

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, parts))
        await until_in_time(
            lambda: bool(heard) and heard[0].workers() is not None,
            made.clock,
            "make its workers",
        )
        [service] = heard
        tools = await service.tools_in_use()
        assert tools is not None and not isinstance(tools, Failure), tools
        assert "current_time" in [entry.spec.name for entry in tools.list_tools()]
        before = len(built)
        await service.connectors_changed()
        again = await service.tools_in_use()
        assert again is not None and not isinstance(again, Failure), again
        assert len(built) == before + 1
        # A sheet is looked up again with these too, and under the same rules.
        for private in (False, True):
            reads = await look_ups[0].reads(private)
            assert reads is not None and not isinstance(reads, Failure), reads
            assert reads.sets == (mail,)
            assert reads.rules
            assert "current_time" in [
                each.spec.name for each in reads.tools.list_tools()
            ]
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
