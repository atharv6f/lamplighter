"""Each copy's tools in the service: kept for its next run, closed for another's."""

import asyncio
import dataclasses
import sqlite3
from pathlib import Path

import pytest

from lamplighter.adapters import FakeExecutor, ScriptedReply
from lamplighter.adapters.in_memory import (
    InMemoryRepoHost,
    InMemoryRepoRemote,
    InMemoryTestRunner,
    InMemoryWorkspace,
    MadeUpPull,
    MadeUpRepo,
    MadeUpStage,
)
from lamplighter.adapters.sqlite import SqliteEventLog, open_database
from lamplighter.app.chat import Tooling
from lamplighter.app.coding_parts import CodingBuild, CopyTooling, CopyToolings
from lamplighter.app.config import Config
from lamplighter.app.config_record import config_record
from lamplighter.app.model_set import ModelSet
from lamplighter.app.own_files import ReadSkill
from lamplighter.app.service import ServiceStores, run_service
from lamplighter.app.skill_header import skill_file_text, with_kept_mark
from lamplighter.core import (
    NO_CODE_SETTINGS,
    UPCASTERS,
    ReviewStartParts,
)
from lamplighter.core.coding_refusal import TURNED_AWAY
from lamplighter.core.event_types import TOOL_RESULT
from lamplighter.core.review_start import NO_GITHUB
from lamplighter.ports import (
    RUN_STARTED,
    Accepted,
    BlobStore,
    Clock,
    Event,
    Failure,
    Inbound,
    Inbox,
    InboxEntry,
    JsonObject,
    ModelRequest,
    PullAsk,
    PullHeads,
    TestReport,
    TextPart,
    ToolCallPart,
    ToolResult,
    WorkspaceAsk,
    WorkspaceHandle,
    WorkspaceRequest,
    config_record_id,
    from_stored,
    session_workspace_id,
)
from tests.config_kit import loaded
from tests.contract.remotes import OWN
from tests.fake_clock import FakeClock
from tests.model_by_request import Choose, assistant_turns, model_set
from tests.rollout_kit import override
from tests.service_kit import (
    USAGE,
    HeldModel,
    Served,
    answers,
    deps_given,
    ended,
    in_use,
    sent_starting,
    served,
    stop_politely,
    until,
    until_in_time,
    wired_as_main,
)
from tests.stub_tools import LoadsNothing, StubTools
from tests.test_coding_start import refusal
from tests.test_service_run_config import (
    every_event,
    own_id,
    started_on,
    stored_variant,
)
from tests.tooling_kit import ENDED_WELL
from tests.workspace_kit import CODE_RULES, REPOS, SHOP, code_request

ONE = "w" + "1" * 16
TWO = "w" + "2" * 16
AT = "2026-11-26T07:30:00.000Z"
PASSED_TESTS = TestReport("exited", 0, "1 passed in 0.10s", None, 100)


CONFIG_ID = "made-up-config"
OTHER_CONFIG_ID = "made-up-other-config"


def handles(folder: Path) -> tuple[WorkspaceHandle, WorkspaceHandle]:
    """Two copies of the made-up repository."""
    workspace = InMemoryWorkspace(folder, REPOS, {"shop": CODE_RULES})

    async def made() -> tuple[WorkspaceHandle, WorkspaceHandle]:
        first = await workspace.create(ONE, code_request(), AT)
        second = await workspace.create(TWO, code_request(), AT)
        assert isinstance(first, WorkspaceHandle), first
        assert isinstance(second, WorkspaceHandle), second
        return first, second

    return asyncio.run(made())


class CopyExecutor(FakeExecutor):
    """A fake executor whose record of its wall names its copy's folder."""

    def __init__(self, work: Path) -> None:
        super().__init__(work, lambda command: ENDED_WELL)
        self.copy = str(work)

    def wall(self) -> JsonObject:
        return {"adapter": "fake", "copy": self.copy}


class Builds:
    """A builder of each copy's tools that notes each one it made and closed."""

    def __init__(self, clock: Clock) -> None:
        self.clock = clock
        self.made: list[Tooling] = []
        self.closed: list[Tooling] = []
        self.busy: set[str] = set()
        self.configs: list[Config] = []

    def __call__(self, config: Config, handle: WorkspaceHandle) -> CopyTooling:
        self.configs.append(config)
        executor = CopyExecutor(Path(handle.folder))
        tooling = Tooling(LoadsNothing(self.clock), executor)
        self.made.append(tooling)
        copy = handle.workspace_id
        return CopyTooling(
            tooling, lambda: self.closed.append(tooling), lambda: copy in self.busy
        )


def test_a_copy_s_tools_are_kept_until_another_copy_s_are_made(
    tmp_path: Path,
) -> None:
    builds = Builds(FakeClock())
    copies = CopyToolings(builds, lambda: 0)
    config = loaded(tmp_path / "config")
    one, two = handles(tmp_path)
    first = copies.of(CONFIG_ID, config, one)
    assert copies.of(CONFIG_ID, config, one) is first
    assert builds.closed == []
    other = copies.of(CONFIG_ID, config, two)
    assert builds.made == [first, other]
    assert builds.closed == [first]
    # Back to the first copy: its tools are made again, as the old ones are closed.
    again = copies.of(CONFIG_ID, config, one)
    assert again is not first
    assert builds.closed == [first, other]


def test_a_copy_s_tools_are_each_config_s_own(tmp_path: Path) -> None:
    builds = Builds(FakeClock())
    copies = CopyToolings(builds, lambda: 0)
    config = loaded(tmp_path / "config")
    other_config = loaded(tmp_path / "other config")
    assert other_config != config
    one, _ = handles(tmp_path)
    first = copies.of(CONFIG_ID, config, one)
    # A run on another config in the same copy gets tools of that config.
    other = copies.of(OTHER_CONFIG_ID, other_config, one)
    assert other is not first
    assert builds.configs == [config, other_config]
    assert builds.closed == [first]
    assert copies.of(OTHER_CONFIG_ID, other_config, one) is other


def test_a_copy_s_busy_tools_are_kept_and_closed_once_idle(tmp_path: Path) -> None:
    builds = Builds(FakeClock())
    copies = CopyToolings(builds, lambda: 0)
    config = loaded(tmp_path / "config")
    one, two = handles(tmp_path)
    first = copies.of(CONFIG_ID, config, one)
    builds.busy.add(ONE)
    other = copies.of(CONFIG_ID, config, two)
    assert builds.closed == []
    # The copy's next run gets the same tools, still guarding the write.
    assert copies.of(CONFIG_ID, config, one) is first
    assert builds.closed == [other]
    builds.busy.clear()
    copies.of(CONFIG_ID, config, two)
    assert builds.closed == [other, first]


def test_every_kept_copy_s_tools_are_closed_at_the_stop_busy_ones_too(
    tmp_path: Path,
) -> None:
    builds = Builds(FakeClock())
    copies = CopyToolings(builds, lambda: 0)
    config = loaded(tmp_path / "config")
    one, two = handles(tmp_path)
    first = copies.of(CONFIG_ID, config, one)
    builds.busy.add(ONE)
    other = copies.of(CONFIG_ID, config, two)
    copies.close_all()
    assert builds.closed == [first, other]
    # Nothing is kept, so a later ask makes the copy's tools again.
    assert copies.of(CONFIG_ID, config, one) is not first


def test_tools_kept_from_before_a_connector_swap_are_made_again(
    tmp_path: Path,
) -> None:
    builds = Builds(FakeClock())
    swaps = [0]
    copies = CopyToolings(builds, lambda: swaps[0])
    config = loaded(tmp_path / "config")
    one, _ = handles(tmp_path)
    first = copies.of(CONFIG_ID, config, one)
    builds.busy.add(ONE)
    swaps[0] = 1
    # Your connectors changed: the copy's next run gets tools on the new
    # ones, and the old ones, still busy, are closed once idle.
    after = copies.of(CONFIG_ID, config, one)
    assert after is not first
    assert builds.closed == []
    builds.busy.clear()
    assert copies.of(CONFIG_ID, config, one) is after
    assert builds.closed == [first]


class AskingInbox:
    """An inbox that puts the copy's ask on every message, as `code` will."""

    def __init__(
        self, inner: Inbox, request: WorkspaceRequest, review: PullAsk | None
    ) -> None:
        self._inner = inner
        self._request = request
        self._review = review

    async def accept(self, inbound: Inbound) -> Accepted | Failure:
        if inbound.kind != "message":
            return await self._inner.accept(inbound)
        asked = WorkspaceAsk(ONE, self._request, self._review)
        kept = inbound.kept_here or self._request.kept_here
        return await self._inner.accept(
            dataclasses.replace(inbound, workspace=asked, kept_here=kept)
        )

    async def pending(self) -> tuple[InboxEntry, ...] | Failure:
        return await self._inner.pending()

    async def mark_routed(
        self, inbox_id: int, session_id: str, seq: int
    ) -> None | Failure:
        return await self._inner.mark_routed(inbox_id, session_id, seq)

    async def session_of(self, channel: str, native_id: str) -> str | None | Failure:
        return await self._inner.session_of(channel, native_id)


@dataclasses.dataclass(frozen=True)
class CodingServed:
    """A service whose sessions ask for one copy, and the copy tools it made."""

    served: Served
    built: Builds


async def no_runs_left() -> tuple[str, ...]:
    """Clear the tests' runs a stopped service left: none, so nothing fails."""
    return ()


async def said(problem: str | None) -> str | None:
    """The answer of a made-up git asked for its version."""
    return problem


def coding_served(
    folder: Path,
    copies: Path,
    request: WorkspaceRequest,
    git_said: str | None = None,
    choose: Choose = answers,
    review: PullAsk | None = None,
) -> CodingServed:
    coded = coding_on(served(folder, choose), copies, git_said)
    made = coded.served
    opened = made.parts.open_stores

    def open_stores(at: Path) -> ServiceStores | Failure:
        stores = opened(at)
        if isinstance(stores, Failure):
            return stores
        inbox = AskingInbox(stores.stores.inbox, request, review)
        return dataclasses.replace(
            stores, stores=dataclasses.replace(stores.stores, inbox=inbox)
        )

    parts = dataclasses.replace(made.parts, open_stores=open_stores)
    return dataclasses.replace(coded, served=dataclasses.replace(made, parts=parts))


def coding_on(made: Served, copies: Path, git_said: str | None = None) -> CodingServed:
    """Give the service with coding on, its copies under `copies`."""
    built = Builds(made.clock)

    def tooling(
        config: Config, blobs: BlobStore, handle: WorkspaceHandle
    ) -> CopyTooling:
        del blobs
        return built(config, handle)

    coding = CodingBuild(
        workspace=InMemoryWorkspace(copies, REPOS, {"shop": CODE_RULES}),
        rules={"shop": CODE_RULES},
        tooling=tooling,
        git_problem=lambda: said(git_said),
        clear_test_runs=no_runs_left,
        # No review starts here: the remote has no pull request to fetch.
        review=ReviewStartParts(
            InMemoryRepoRemote(REPOS, {}), InMemoryTestRunner(lambda _: None), {}
        ),
        default_branches={"shop": "main"},
        tests=InMemoryTestRunner(lambda _: PASSED_TESTS),
        host=InMemoryRepoHost(()),
    )
    parts = dataclasses.replace(made.parts, coding=coding)
    return CodingServed(dataclasses.replace(made, parts=parts), built)


def test_the_service_runs_a_coding_session_on_its_copy_s_tools(
    short_tmp: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    given = deps_given(monkeypatch)
    coded = coding_served(short_tmp, tmp_path / "copies", code_request())
    made = coded.served

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("Hello.")
        await until(lambda: bool(sent_starting(made.api, "Answer 1.")), "answer")
        made.api.message("Again.")
        await until_in_time(
            lambda: bool(sent_starting(made.api, "Answer 2.")), made.clock, "answer"
        )
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    # Both runs were in the one copy, on the tools made for it at the first,
    # which were kept between them and closed as the service stopped.
    (tooling,) = coded.built.made
    assert coded.built.closed == [tooling]
    # Each run's wall is the copy's, as its executor records it.
    walls = [event.payload["wall"] for event in runs_started(made.folder)]
    assert walls == [tooling.executor.wall()] * 2
    # The copy is the session's alone, so its changes wait for no other run's.
    assert [deps.folder_turns for deps in given] == [None, None]


def test_code_on_telegram_starts_a_session_in_a_copy_of_the_repository(
    short_tmp: Path, tmp_path: Path
) -> None:
    coded = coding_on(served(short_tmp), tmp_path / "copies")
    made = coded.served

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("/code shop Add a discount.")
        await until(lambda: bool(sent_starting(made.api, "Answer 1.")), "answer")
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    (started,) = runs_started(made.folder)
    asked = from_stored(WorkspaceAsk, started.payload["asked"])
    assert asked.request is not None
    assert asked.request.repo == "shop" and asked.request.mode == "code"
    assert asked.workspace_id == session_workspace_id(started.session_id)
    (tooling,) = coded.built.made
    assert started.payload["wall"] == tooling.executor.wall()


def test_review_on_telegram_asks_for_a_review_against_the_default_branch(
    short_tmp: Path, tmp_path: Path
) -> None:
    coded = coding_on(served(short_tmp), tmp_path / "copies")
    made = coded.served
    # The repository has no GitHub name here, so the start refuses it,
    # which shows the review reached the coding lane.
    refused = refusal(NO_GITHUB.format(repo="shop"))

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("/review shop 42")
        await until(lambda: bool(sent_starting(made.api, refused)), "refuse")
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0


def test_after_a_refused_code_a_message_is_told_it_was_not_read(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    refusal = f"This coding session cannot work in its copy: {NO_CODE_SETTINGS}"

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("/code shop Add a discount.")
        await until(lambda: bool(sent_starting(made.api, refusal)), "refuse")
        # The refused session is the chat's current one.
        made.api.message("Hello again.")
        await until_in_time(
            lambda: bool(sent_starting(made.api, TURNED_AWAY)), made.clock, "tell"
        )
        made.api.message("/new")
        made.api.message("Hello.")
        await until_in_time(
            lambda: bool(sent_starting(made.api, "Answer 1.")), made.clock, "answer"
        )
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0


def variant_answers(request: ModelRequest) -> ScriptedReply:
    """The variant config's own model, told apart by its words."""
    del request
    return ScriptedReply((TextPart(text="Variant answer."),), "end", USAGE)


def test_runs_on_two_configs_in_one_copy_get_each_config_s_tools_and_models(
    short_tmp: Path, tmp_path: Path
) -> None:
    coded = coding_served(short_tmp, tmp_path / "copies", code_request())
    made = coded.served
    variant = stored_variant(made)
    variant_model = HeldModel(variant_answers, made.clock, False)
    own_models = made.parts.models

    def models(config: Config) -> ModelSet:
        if config_record_id(config_record(config)) == variant:
            return model_set(config, variant_model)
        return own_models(config)

    made = dataclasses.replace(
        made, parts=dataclasses.replace(made.parts, models=models)
    )
    rollout = made.parts.rollout

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("Hello.")
        await until(lambda: bool(sent_starting(made.api, "Answer 1.")), "answer")
        # The next run of the same session, in the same copy, takes the variant.
        assert await rollout.append(override(variant, own_id(made))) is None
        made.api.message("Again.")
        await until_in_time(
            lambda: bool(sent_starting(made.api, "Variant answer.")),
            made.clock,
            "the variant's answer",
        )
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    assert started_on(made.folder) == [own_id(made), variant]
    # One set of tools in the copy for each config, each built on its own.
    built_on = [config_record_id(config_record(c)) for c in coded.built.configs]
    assert built_on == [own_id(made), variant]
    # The first config's were closed as the variant's were made, and the
    # variant's as the service stopped.
    first, second = coded.built.made
    assert coded.built.closed == [first, second]


def proposes_a_job(request: ModelRequest) -> ScriptedReply:
    """Call the job tool at the first step, then answer."""
    if assistant_turns(request) == 0:
        call = ToolCallPart(id="c1", name="propose_job", arguments={})
        return ScriptedReply((call,), "tool_calls", USAGE)
    return answers(request)


def test_a_run_in_a_copy_can_call_the_job_tool_its_spec_lists(
    short_tmp: Path, tmp_path: Path
) -> None:
    coded = coding_served(
        short_tmp, tmp_path / "copies", code_request(), choose=proposes_a_job
    )
    made = coded.served

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("Hello.")
        await until(lambda: bool(sent_starting(made.api, "Answer ")), "answer")
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    (result,) = [
        event
        for event in every_event(made.folder)
        if event.type == TOOL_RESULT and event.payload["call_id"] == "c1"
    ]
    # The job tool itself refused the empty proposal: the call reached it.
    assert "unknown" not in str(result.payload).lower()


class ListedTools:
    """A model that reads the time once, then answers, noting what is listed."""

    def __init__(self) -> None:
        self.listed: list[set[str]] = []

    def __call__(self, request: ModelRequest) -> ScriptedReply:
        self.listed.append({tool.name for tool in request.tools})
        if assistant_turns(request) == 0:
            call = ToolCallPart(id="c1", name="current_time", arguments={})
            return ScriptedReply((call,), "tool_calls", USAGE)
        return answers(request)


class HiddenTime(StubTools):
    """Stub tools whose time comes with a character no one can see."""

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        found = await super().call(name, arguments, confirmed)
        if isinstance(found, Failure):
            return found
        return dataclasses.replace(found, text=found.text + "\u200b")


def test_a_review_s_run_in_the_service_reads_shown_text_and_lists_no_job_tool(
    short_tmp: Path, tmp_path: Path
) -> None:
    # A review's copy at a pull request fetched for it, as its start makes.
    stage = MadeUpStage()
    repos = {"shop": MadeUpRepo(SHOP.branches)}
    pulls = {OWN: MadeUpPull("discount", own=True)}
    remote = InMemoryRepoRemote(repos, {"shop": pulls}, stage=stage)
    heads = asyncio.run(remote.fetch_pull("shop", OWN, "main", ONE))
    assert isinstance(heads, PullHeads), heads
    request = dataclasses.replace(
        code_request(),
        base=heads.merge_base,
        head=heads.head,
        mode="review",
        pull=OWN,
        head_is_own=True,
    )
    model = ListedTools()
    review = PullAsk("shop", OWN, "main")
    coded = coding_served(
        short_tmp, tmp_path / "copies", request, choose=model, review=review
    )
    made = coded.served
    coding = made.parts.coding
    assert isinstance(coding, CodingBuild)
    workspace = InMemoryWorkspace(
        tmp_path / "copies", repos, {"shop": CODE_RULES}, stage
    )
    github = {"shop": "made-up-owner/shop"}

    def hidden_time(
        config: Config, blobs: BlobStore, handle: WorkspaceHandle
    ) -> CopyTooling:
        del config, blobs
        tooling = Tooling(HiddenTime(made.clock), CopyExecutor(Path(handle.folder)))
        return CopyTooling(tooling, lambda: None, lambda: False)

    reviewing = dataclasses.replace(
        coding,
        workspace=workspace,
        tooling=hidden_time,
        review=dataclasses.replace(coding.review, github=github),
    )
    made = dataclasses.replace(
        made, parts=dataclasses.replace(made.parts, coding=reviewing)
    )

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("Review it.")
        await until(lambda: bool(sent_starting(made.api, "Answer ")), "answer")
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    # The copy's own tools are listed, and the job tool every other run in
    # a copy lists is not.
    first, _ = model.listed
    assert "current_time" in first and "propose_job" not in first
    # What the copy's tool gave is saved, and read, with the character shown.
    (result,) = [
        event for event in every_event(made.folder) if event.type == TOOL_RESULT
    ]
    text = result.payload["text"]
    assert isinstance(text, str) and text.endswith("⟨U+200B⟩")
    assert "\u200b" not in text


def runs_started(folder: Path) -> list[Event]:
    """Every run_started event in the service's store."""
    connection = open_database(folder / "state.db", 5.0)
    assert isinstance(connection, sqlite3.Connection)
    try:
        log = SqliteEventLog(connection, UPCASTERS, 4_194_304)
        found = asyncio.run(log.tail(0, 1_000))
    finally:
        connection.close()
    assert not isinstance(found, Failure), found
    return [event for event in found if event.type == RUN_STARTED]


def test_a_copy_kept_here_has_the_tools_every_copy_has(
    short_tmp: Path, tmp_path: Path
) -> None:
    request = dataclasses.replace(code_request(), kept_here=True)
    coded = coding_served(short_tmp, tmp_path / "copies", request)
    made = wired_as_main(coded.served)

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("Hello.")
        await until(lambda: bool(made.model.requests), "ask the model")
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    assert len(coded.built.made) == 1
    names = {tool.name for tool in made.model.requests[0].tools}
    assert {"propose_job", "propose_skill"} <= names


@pytest.mark.parametrize("kept_here", [True, False])
def test_only_a_copy_kept_here_loads_the_skills_kept_here(
    short_tmp: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kept_here: bool
) -> None:
    given = deps_given(monkeypatch)
    request = dataclasses.replace(code_request(), kept_here=kept_here)
    made = coding_served(short_tmp, tmp_path / "copies", request).served
    text = with_kept_mark(skill_file_text("trips", "Trips.", "Pack.\n"))
    skill = ReadSkill("trips", "Trips.", "Pack.\n", (), (), text, kept_here=True)
    own = dataclasses.replace(made.config.own, skills=(skill,))
    config = dataclasses.replace(made.config, own=own)
    parts = dataclasses.replace(made.parts, rollout=in_use(config))
    made = dataclasses.replace(made, config=config, parts=parts)

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("Hello.")
        await until(lambda: bool(made.model.requests), "ask the model")
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    assert ("trips" in str(made.model.requests[0])) is kept_here
    found = asyncio.run(given[0].tools.call("load_skill", {"name": "trips"}))
    loaded = isinstance(found, ToolResult) and "Pack." in found.text
    assert loaded is kept_here


def test_a_git_without_the_fix_refuses_every_coding_session(
    short_tmp: Path, tmp_path: Path
) -> None:
    problem = "code.git is git 2.51.2, which lacks the fix."
    coded = coding_served(short_tmp, tmp_path / "copies", code_request(), problem)
    made = coded.served
    refusal = f"This coding session cannot work in its copy: {problem}"

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("Hello.")
        await until(lambda: bool(sent_starting(made.api, refusal)), "refuse")
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    assert coded.built.made == []
