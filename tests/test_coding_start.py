"""A coding session's turns in the worker: in its copy, held back, or refused."""

import asyncio
import dataclasses
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest

from lamplighter.adapters import ScriptedReply, ScriptedTool, ScriptedTools
from lamplighter.adapters.coding_tools import CodingTools
from lamplighter.adapters.in_memory import (
    InMemoryRepoRemote,
    InMemoryTestRunner,
    InMemoryWorkspace,
)
from lamplighter.adapters.made_up_world import MadeUpWorld, WorldTools
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.core.coding_refusal import TURNED_AWAY
from lamplighter.core.coding_spec import coding_spec, job_coding_spec
from lamplighter.core.coding_start import (
    COPY_KEPT_HERE,
    RETRY_AFTER,
    CodingParts,
    CodingStarts,
    CodingTurn,
    CopyDeps,
    CopyParts,
    HeldBack,
)
from lamplighter.core.event_types import READ_VERSION, SESSION_STARTED
from lamplighter.core.harness_texts import SUB_RUN_TOOLS_GONE
from lamplighter.core.job_runs import job_inbound
from lamplighter.core.link import Outside, fold, new_fold
from lamplighter.core.next_move import EndRun
from lamplighter.core.review_start import ReviewStartParts
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_ending import TurnEnd, end_run
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import view_of
from lamplighter.core.session_copy import kept_handle
from lamplighter.core.session_lanes import CODE_LANE, Lane
from lamplighter.core.user_message import user_message_payload
from lamplighter.core.worker_queue import ReadySessions
from lamplighter.ports import (
    RUN_END,
    RUN_STARTED,
    UNDO_PLANNED,
    USER_MESSAGE,
    EffectResult,
    Event,
    Failure,
    Inbound,
    JsonObject,
    JsonValue,
    NewEvent,
    Outbound,
    Outbox,
    TestReport,
    TextPart,
    ToolCallPart,
    ToolResult,
    ToolSpec,
    WorkspaceAsk,
    WorkspaceHandle,
    WorkspaceInfo,
    WorkspaceRequest,
    inbound_event_id,
    to_plain,
    turned_away_out_id,
    utc_text,
    workspace_notice_out_id,
)
from tests.footer_kit import passed_in_copy
from tests.loop_kit import Loop, in_memory, in_order, note_tools
from tests.model_by_request import ModelByRequest
from tests.question_kit import (
    DONE,
    USAGE,
    Joined,
    Scene,
    asks,
    put,
    results,
    scene_of,
)
from tests.run_history import CLAIMS_CHECK, MODEL_NAME, SPEC, reply_payload
from tests.sub_run_kit import (
    CHILD_TURNS,
    OPEN_SPEC,
    PARENT_SPEC,
    PARENT_TURNS,
    Children,
    by_run,
)
from tests.test_job_runs import SESSION as JOB_SESSION
from tests.test_job_runs import row_of as job_row
from tests.test_run_turn import FailingLog, FailingOutbox
from tests.test_service_worker import ASKING, AT_1, AT_2, AT_3, SCREEN_CHANNEL, chat
from tests.test_service_worker import Service as ChatService
from tests.waiting_clock import JumpingClock
from tests.workspace_kit import CODE_RULES, REPOS, code_request, ends_with_a_save


@dataclass
class Service(ChatService):
    """The worker kit, with its one worker on the coding lane."""

    lanes: tuple[Lane, ...] = (CODE_LANE,)


ONE = "w" + "1" * 16
OBJECT: JsonObject = {"type": "object", "properties": {}}
ASK = WorkspaceAsk(ONE, code_request())
IN_COPY = ScriptedReply((TextPart(text="Done in the copy."),), "end", USAGE)
PRIVATELY = ScriptedReply((TextPart(text="Done privately."),), "end", USAGE)
# The start of a run in the copy ASK asks for, as a run saves it now.
STARTED: JsonObject = {
    "kept_here": False,
    "trigger": "message",
    "attempt": 0,
    "check": CLAIMS_CHECK,
    "asked": to_plain(ASK),
}


def wall_of(handle: WorkspaceHandle) -> dict[str, str]:
    return {"system": "made-up", "copy": handle.folder}


class CopyPorts:
    """The ports of a run in a copy, here the loop's with a model of its own words."""

    def __init__(self, deps: Deps, reply: ScriptedReply | None = None) -> None:
        self.deps = deps
        self.reply = reply
        self.asked: list[WorkspaceHandle] = []
        self.models: list[ModelByRequest] = []

    def __call__(self, handle: WorkspaceHandle) -> CopyDeps | Failure:
        self.asked.append(handle)
        if self.reply is None:
            return CopyDeps(self.deps, wall_of(handle))
        model = ModelByRequest(in_order(*[self.reply] * 10))
        self.models.append(model)
        return CopyDeps(
            dataclasses.replace(self.deps, models={MODEL_NAME: model}), wall_of(handle)
        )


class FailingWorkspace(InMemoryWorkspace):
    """A workspace whose creates fail as given, then make the copy."""

    def __init__(
        self, root: Path, failures: list[Failure], clock: JumpingClock
    ) -> None:
        super().__init__(root, REPOS, {"shop": CODE_RULES})
        self.failures = failures
        self.clock = clock
        self.tried_at: list[float] = []

    async def create(
        self, workspace_id: str, request: WorkspaceRequest, now: str
    ) -> WorkspaceHandle | Failure:
        self.tried_at.append(self.clock.monotonic())
        if self.failures:
            return self.failures.pop(0)
        return await super().create(workspace_id, request, now)


PASSED = TestReport("exited", 0, "1 passed in 0.10s", None, 100)


def parts_of(
    workspace: InMemoryWorkspace, review: ReviewStartParts | None = None
) -> CodingParts:
    """Give the coding parts on `workspace`, with a remote of no pulls by default."""
    if review is None:
        remote = InMemoryRepoRemote(REPOS, {})
        review = ReviewStartParts(remote, InMemoryTestRunner(lambda _: PASSED), {})
    return CodingParts(workspace=workspace, rules={"shop": CODE_RULES}, review=review)


def copies_of(shown: CopyPorts, kept_here: CopyPorts | None = None) -> CopyParts:
    return CopyParts(shown=shown, kept_here=kept_here or shown)


def coding_chat(native_id: str, session_id: str, at: str = AT_1) -> Inbound:
    return dataclasses.replace(
        chat(native_id, session_id, "telegram", at), workspace=ASK
    )


def coding_service(
    tmp_path: Path, loop: Loop | None = None
) -> tuple[Service, InMemoryWorkspace, CopyPorts, CopyPorts]:
    loop = loop or in_memory(ModelByRequest(in_order(*[DONE] * 10)), JumpingClock())
    workspace = InMemoryWorkspace(tmp_path / "copies", REPOS, {"shop": CODE_RULES})
    shown = CopyPorts(loop.deps, IN_COPY)
    kept_here = CopyPorts(loop.deps, PRIVATELY)
    made = Service(loop, coding=parts_of(workspace), copies=copies_of(shown, kept_here))
    return made, workspace, shown, kept_here


def runs_started(events: tuple[Event, ...]) -> list[Event]:
    return [event for event in events if event.type == RUN_STARTED]


def test_a_coding_session_runs_in_its_copy_on_the_coding_spec(tmp_path: Path) -> None:
    made, workspace, shown, kept_here = coding_service(tmp_path)

    async def scenario() -> tuple[Event, ...]:
        await made.say(coding_chat("n1", "sess-a"))
        await made.work_until(lambda: bool(made.phone.sent))
        return await made.events("sess-a")

    events = asyncio.run(scenario())
    handle = shown.asked[0]
    assert handle.workspace_id == ONE
    (started,) = runs_started(events)
    expected = coding_spec(SPEC, handle, CODE_RULES, wall_of(handle))
    assert started.payload["config_id"] == expected.config_id
    assert started.payload["workspace"] == kept_handle(handle)
    assert started.payload["wall"] == wall_of(handle)
    # The copy's own ports ran it, and not the kept ones.
    assert [out.text for out in made.phone.sent] == [
        passed_in_copy("Done in the copy.", ONE)
    ]
    assert kept_here.asked == []
    assert [info.workspace_id for info in _listed(workspace)] == [ONE]
    # The run saved its copy through the workspace that made it.
    assert ends_with_a_save(events)


def test_a_reply_under_a_coding_job_runs_in_its_copy_as_a_chat(tmp_path: Path) -> None:
    made, _, shown, _ = coding_service(tmp_path)
    # A coding job's run is judged by its repository's tests.
    tests = InMemoryTestRunner(lambda _: PASSED)
    shown.deps = dataclasses.replace(shown.deps, tests=tests)
    request = code_request(job="morning-notes")
    row = job_row()

    async def scenario() -> tuple[Event, ...]:
        assert await made.ledger.record_tick((row,), {}, ()) is None
        await made.say(job_inbound(row, WorkspaceAsk(ONE, request)))
        await made.work_until(lambda: len(made.settled) == 1)
        await made.say(chat("n1", JOB_SESSION, "telegram", AT_2))
        await made.work_until(lambda: len(made.settled) == 2)
        return await made.events(JOB_SESSION)

    job, yours = runs_started(asyncio.run(scenario()))
    handle = shown.asked[0]
    of_the_job = job_coding_spec(SPEC, handle, CODE_RULES, wall_of(handle))
    of_a_chat = coding_spec(SPEC, handle, CODE_RULES, wall_of(handle))
    assert job.payload["config_id"] == of_the_job.config_id
    assert yours.payload["config_id"] == of_a_chat.config_id
    assert yours.payload["check"] == CLAIMS_CHECK


def test_a_coding_run_s_reply_is_sent_as_the_model_wrote_it(tmp_path: Path) -> None:
    made, _, shown, _ = coding_service(tmp_path)
    shown.reply = ScriptedReply((TextPart(text="Done.\u200b"),), "end", USAGE)

    async def scenario() -> None:
        await made.say(coding_chat("n1", "sess-a"))
        await made.work_until(lambda: bool(made.phone.sent))

    asyncio.run(scenario())
    (reply,) = made.phone.sent
    # Only a review's reply is shown so: your own copy's words are yours.
    assert reply.text.startswith("Done.\u200b\n")


def _listed(workspace: InMemoryWorkspace) -> tuple[WorkspaceInfo, ...]:
    listed = asyncio.run(workspace.workspaces())
    assert not isinstance(listed, Failure), listed
    return tuple(listed)


def on_this_mac(spec: RunSpec) -> RunSpec:
    """The spec with its one model kept on this Mac, so a kept run may use it."""
    (model,) = spec.models
    local = dataclasses.replace(
        model, profile=dataclasses.replace(model.profile, stays_on_mac=True)
    )
    return dataclasses.replace(spec, models=(local,))


def test_a_copy_kept_here_runs_on_the_ports_for_it(tmp_path: Path) -> None:
    made, _, shown, kept_here = coding_service(tmp_path)
    made.spec = on_this_mac(SPEC)
    secret = dataclasses.replace(
        ASK, request=dataclasses.replace(code_request(), kept_here=True)
    )

    async def scenario() -> tuple[Event, ...]:
        # A kept session's messages stay on this Mac, so its screen shows them.
        row = dataclasses.replace(
            chat("n1", "sess-a", SCREEN_CHANNEL, AT_1), workspace=secret
        )
        await made.say(row)
        await made.work_until(lambda: bool(made.screen.sent))
        return await made.events("sess-a")

    events = asyncio.run(scenario())
    (handle,) = kept_here.asked
    assert handle.kept_here is True
    (started,) = runs_started(events)
    assert started.payload["kept_here"] is True
    assert [out.text for out in made.screen.sent] == [
        passed_in_copy("Done privately.", ONE)
    ]
    assert shown.asked == []


class KeptSpecs(Service):
    """A service whose spec is kept here when the worker asks for a kept one."""

    def spec_for(self, kept_here: bool) -> RunSpec:
        self.specs.append(kept_here)
        return dataclasses.replace(self.spec, kept_here=kept_here)


def test_a_chat_elsewhere_does_not_start_in_a_copy_worked_in_here_since(
    tmp_path: Path,
) -> None:
    made, workspace, shown, _ = coding_service(tmp_path)

    async def scenario() -> None:
        await made.say(coding_chat("n1", "sess-a"))
        await made.work_until(lambda: bool(made.phone.sent))
        # Another session, on a model on this Mac, works in the same copy.
        assert await workspace.mark_kept_here(ONE, AT_2) is None
        await made.say(coding_chat("n2", "sess-a"))
        await made.work_until(lambda: len(made.phone.sent) == 2)

    asyncio.run(scenario())
    assert COPY_KEPT_HERE in made.phone.sent[-1].text
    assert len(shown.asked) == 1


def test_a_chat_kept_here_runs_its_copy_on_the_ports_for_it(tmp_path: Path) -> None:
    loop = in_memory(ModelByRequest(in_order(*[DONE] * 10)), JumpingClock())
    workspace = InMemoryWorkspace(tmp_path / "copies", REPOS, {"shop": CODE_RULES})
    shown = CopyPorts(loop.deps, IN_COPY)
    kept_here = CopyPorts(loop.deps, PRIVATELY)
    parts = parts_of(workspace)
    copies = copies_of(shown, kept_here)
    made = KeptSpecs(loop, spec=on_this_mac(SPEC), coding=parts, copies=copies)

    async def scenario() -> None:
        # The copy is not kept here, but the chat is.
        row = dataclasses.replace(
            chat("n1", "sess-a", SCREEN_CHANNEL, AT_1), workspace=ASK, kept_here=True
        )
        await made.say(row)
        await made.work_until(lambda: bool(made.screen.sent))

    asyncio.run(scenario())
    (handle,) = kept_here.asked
    # The copy is marked before the run can write in it.
    assert handle.kept_here is True
    assert [copy.kept_here for copy in _listed(workspace)] == [True]
    assert [out.text for out in made.screen.sent] == [
        passed_in_copy("Done privately.", ONE)
    ]
    assert shown.asked == []


def test_a_session_that_asks_for_no_copy_runs_as_before(tmp_path: Path) -> None:
    coding, workspace, shown, kept_here = coding_service(tmp_path)
    # A chat is the chat lane's worker's to carry on, with coding on.
    copies = copies_of(shown, kept_here)
    made = ChatService(coding.loop, coding=coding.coding, copies=copies)

    async def scenario() -> None:
        await made.say(chat("n1", "sess-a", "telegram", AT_1))
        await made.work_until(lambda: bool(made.phone.sent))

    asyncio.run(scenario())
    assert [out.text for out in made.phone.sent] == ["Done."]
    assert shown.asked == []
    assert _listed(workspace) == ()
    assert workspace.processes_ended == []


def test_each_turn_in_a_copy_ends_what_it_left_behind_the_wall(
    tmp_path: Path,
) -> None:
    made, workspace, _, _ = coding_service(tmp_path)

    async def scenario() -> None:
        await made.say(coding_chat("n1", "sess-a"))
        await made.work_until(lambda: bool(made.phone.sent))
        assert workspace.processes_ended == [ONE]
        await made.say(coding_chat("n2", "sess-a", AT_2))
        await made.work_until(lambda: len(made.phone.sent) == 2)

    asyncio.run(scenario())
    assert workspace.processes_ended == [ONE, ONE]


class BrokenLog(FailingLog):
    """A log every append of which fails, so every turn on it fails."""

    async def append(
        self, session_id: str, events: Sequence[NewEvent], expected_seq: int
    ) -> int | Failure:
        self.appends += 1
        return self.failure


def test_a_turn_in_a_copy_that_fails_still_ends_what_it_left(
    tmp_path: Path,
) -> None:
    made, workspace, shown, _ = coding_service(tmp_path)
    log = BrokenLog(shown.deps.log, failing=0)
    shown.deps = dataclasses.replace(shown.deps, log=log)

    async def scenario() -> None:
        await made.say(coding_chat("n1", "sess-a"))
        await made.work_until(lambda: bool(workspace.processes_ended))

    asyncio.run(scenario())
    assert log.appends >= 1
    assert workspace.processes_ended[0] == ONE


def test_processes_that_outlive_a_turn_are_logged_and_the_turn_stands(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    made, workspace, _, _ = coding_service(tmp_path)
    workspace.end_failure = Failure(
        kind="unavailable", effect="unknown", message="One still ran.", source="test"
    )

    async def scenario() -> None:
        await made.say(coding_chat("n1", "sess-a"))
        await made.work_until(lambda: bool(made.phone.sent))

    asyncio.run(scenario())
    assert [out.text for out in made.phone.sent] == [
        passed_in_copy("Done in the copy.", ONE)
    ]
    assert f"Processes left in workspace {ONE}: One still ran." in caplog.text


def test_a_copy_an_open_run_holds_waits_until_that_run_ends(tmp_path: Path) -> None:
    scene = scene_of(asks(put("notes", "made-up")))
    workspace = InMemoryWorkspace(tmp_path / "copies", REPOS, {"shop": CODE_RULES})
    # The copy's ports are the scene's own, whose model asks for a yes.
    ports = CopyPorts(scene.loop.deps)
    made = Service(
        scene.loop, spec=ASKING, coding=parts_of(workspace), copies=copies_of(ports)
    )

    async def scenario() -> None:
        await made.say(coding_chat("n1", "sess-a"))
        await made.work_until(lambda: bool(made.ready.parked) and bool(made.phone.sent))
        # The other session asks for the copy the waiting run holds.
        await made.say(coding_chat("n2", "sess-b", AT_2))
        await made.work_until(lambda: False, most_s=60)
        assert runs_started(await made.events("sess-b")) == []
        assert not made.ready.is_ready("sess-b")
        pending = await made.loop.inbox.pending()
        assert not isinstance(pending, Failure)
        assert [row.inbound.native_id for row in pending] == ["n2"]
        question = made.questions.of("sess-a")
        assert question is not None and question.approval is not None
        pressed = dataclasses.replace(
            chat("p1", "sess-a", "telegram", utc_text(made.loop.clock.now())),
            kind="approval_answer",
            approval_id=question.approval.approval_id,
            answer="yes",
        )
        await made.say(pressed)
        await made.work_until(
            lambda: len(made.phone.sent) >= 3 and not made.ready.is_ready("sess-b")
        )

    asyncio.run(scenario())
    first = asyncio.run(made.events("sess-a"))
    second = asyncio.run(made.events("sess-b"))
    (ended,) = [event for event in first if event.type == RUN_END]
    (started,) = runs_started(second)
    # One process, one log order: the second run began after the first ended.
    assert started.pos > ended.pos


def test_a_run_open_at_the_start_holds_its_copy(tmp_path: Path) -> None:
    made, workspace, _, _ = coding_service(tmp_path)

    async def scenario() -> None:
        at = utc_text(made.loop.clock.now())
        started = NewEvent(
            SESSION_STARTED,
            READ_VERSION[SESSION_STARTED],
            {"channel": "telegram", "mode": None},
            at,
        )
        cut_off = NewEvent(
            RUN_STARTED, READ_VERSION[RUN_STARTED], STARTED, at, run_id="r1"
        )
        saved = await made.loop.log.append("sess-a", (started, cut_off), 0)
        assert not isinstance(saved, Failure), saved
        assert await made.worker.mark_unfinished() is None
        # The open run is made ready, and its own session may use its copy.
        assert made.ready.is_ready("sess-a")
        made.ready.drop("sess-a")
        await made.say(coding_chat("n2", "sess-b", AT_2))
        await made.work_until(lambda: False, most_s=60)

    asyncio.run(scenario())
    assert runs_started(asyncio.run(made.events("sess-b"))) == []
    assert _listed(workspace) == ()


def refusal(message: str) -> str:
    return (
        f"This coding session cannot work in its copy: {message} It takes no"
        " more messages: start a new session."
    )


def types_of(events: tuple[Event, ...]) -> list[str]:
    return [event.type for event in events]


def notices(made: Service) -> list[str]:
    return [out.text for out in made.phone.sent if out.kind == "notice"]


def said(made: Service, text: str) -> int:
    """How many notices begin with `text`: a run's end has its footer under it."""
    return sum(notice.startswith(text) for notice in notices(made))


def test_a_copy_that_cannot_be_made_ends_the_rows_with_one_notice(
    tmp_path: Path,
) -> None:
    made, _, shown, _ = coding_service(tmp_path)
    unknown = dataclasses.replace(ASK, request=code_request(base="no-such-branch"))

    async def scenario() -> None:
        row = dataclasses.replace(coding_chat("n1", "sess-a"), workspace=unknown)
        await made.say(row)
        await made.work_until(lambda: bool(made.phone.sent))
        # A later message of the refused session starts no run elsewhere,
        # and a stop after it is used up with no notice, as nothing runs.
        await made.say(chat("n2", "sess-a", "telegram", AT_2))
        await made.work_until(lambda: False, most_s=60)
        await made.say(stop_of("s1", "sess-a", AT_3))
        await made.work_until(lambda: False, most_s=60)

    asyncio.run(scenario())
    notice, turned_away = made.phone.sent
    assert notice.out_id == workspace_notice_out_id("sess-a")
    assert notice.text == refusal("The base is not a commit of the repository.")
    # You are told the later message was not read, as the session may be
    # your chat's current one.
    assert turned_away.out_id == turned_away_out_id("sess-a", "telegram", "n2")
    assert turned_away.text == TURNED_AWAY
    # The session started with no run, so the notice had a channel to go
    # through. Nothing is left pending, and nothing waits.
    assert types_of(asyncio.run(made.events("sess-a"))) == [SESSION_STARTED]
    assert asyncio.run(made.loop.inbox.pending()) == ()
    assert not made.ready.is_ready("sess-a") and made.ready.parked == {}
    assert shown.asked == []


def test_a_kill_before_a_turned_away_notice_is_put_loses_neither(
    tmp_path: Path,
) -> None:
    made, _, _, _ = coding_service(tmp_path)
    unknown = dataclasses.replace(ASK, request=code_request(base="no-such-branch"))
    enqueue = made.loop.outbox.enqueue
    failing = [
        Failure(kind="unavailable", effect="none", message="Made-up.", source="t")
    ]

    async def failing_once(row: Outbound) -> Failure | None:
        if failing and row.text == TURNED_AWAY:
            return failing.pop()
        return await enqueue(row)

    async def scenario() -> object:
        row = dataclasses.replace(coding_chat("n1", "sess-a"), workspace=unknown)
        await made.say(row)
        await made.work_until(lambda: bool(made.phone.sent))
        # The store fails as the notice is put, as a kill there would leave
        # it: the worker ends, and the message is still pending.
        made.loop.outbox.enqueue = failing_once  # type: ignore[method-assign]  # see above
        await made.say(chat("n2", "sess-a", "telegram", AT_2))
        ended = await made.worker.run()
        pending = await made.loop.inbox.pending()
        assert not isinstance(pending, Failure) and len(pending) == 1
        # Started again, the next worker tells you, once.
        await made.work_until(lambda: len(made.phone.sent) == 2)
        return ended

    assert isinstance(asyncio.run(scenario()), Failure)
    assert notices(made) == [
        refusal("The base is not a commit of the repository."),
        TURNED_AWAY,
    ]
    assert asyncio.run(made.loop.inbox.pending()) == ()


def test_with_no_code_settings_a_coding_session_is_refused(tmp_path: Path) -> None:
    del tmp_path
    loop = in_memory(ModelByRequest(in_order(*[DONE] * 10)), JumpingClock())
    made = Service(loop)

    async def scenario() -> None:
        await made.say(coding_chat("n1", "sess-a"))
        await made.work_until(lambda: bool(made.phone.sent))

    asyncio.run(scenario())
    assert notices(made) == [
        refusal("The settings have no [code] table, so no copy can be made.")
    ]
    assert asyncio.run(made.loop.inbox.pending()) == ()


def unavailable(n: int) -> Failure:
    return Failure(
        kind="unavailable", effect="none", message=f"Made-up fault {n}.", source="t"
    )


def failing_service(
    tmp_path: Path, failures: list[Failure]
) -> tuple[Service, FailingWorkspace]:
    clock = JumpingClock()
    loop = in_memory(ModelByRequest(in_order(*[DONE] * 10)), clock)
    workspace = FailingWorkspace(tmp_path / "copies", failures, clock)
    shown = CopyPorts(loop.deps, IN_COPY)
    return Service(loop, coding=parts_of(workspace), copies=copies_of(shown)), workspace


def gaps(times: list[float]) -> list[float]:
    return [later - earlier for earlier, later in zip(times, times[1:], strict=False)]


def test_a_failing_create_is_tried_after_1_5_and_30_minutes_then_refused(
    tmp_path: Path,
) -> None:
    made, workspace = failing_service(tmp_path, [unavailable(n) for n in range(5)])

    async def scenario() -> None:
        await made.say(coding_chat("n1", "sess-a"))
        await made.work_until(lambda: bool(made.phone.sent), most_s=3 * 3600)

    asyncio.run(scenario())
    assert len(workspace.tried_at) == 4
    waits = [delay.total_seconds() for delay in RETRY_AFTER]
    # Each try comes once its wait is over, within one look of the worker.
    for gap, wait in zip(gaps(workspace.tried_at), waits, strict=True):
        assert wait <= gap <= wait + 15
    assert notices(made) == [refusal("Made-up fault 3.")]
    assert asyncio.run(made.loop.inbox.pending()) == ()
    assert types_of(asyncio.run(made.events("sess-a"))) == [SESSION_STARTED]


class FailingPorts(CopyPorts):
    """Ports in a copy whose tools cannot be had as given, then are."""

    def __init__(
        self, deps: Deps, failures: list[Failure], clock: JumpingClock
    ) -> None:
        super().__init__(deps, IN_COPY)
        self.failures = failures
        self.clock = clock
        self.tried_at: list[float] = []

    def __call__(self, handle: WorkspaceHandle) -> CopyDeps | Failure:
        self.tried_at.append(self.clock.monotonic())
        if self.failures:
            return self.failures.pop(0)
        return super().__call__(handle)


def ports_failing(
    tmp_path: Path, failures: list[Failure]
) -> tuple[Service, FailingPorts]:
    clock = JumpingClock()
    loop = in_memory(ModelByRequest(in_order(*[DONE] * 10)), clock)
    workspace = InMemoryWorkspace(tmp_path / "copies", REPOS, {"shop": CODE_RULES})
    ports = FailingPorts(loop.deps, failures, clock)
    made = Service(loop, coding=parts_of(workspace), copies=copies_of(ports))
    return made, ports


def test_a_copy_s_tools_not_had_hold_the_session_back_then_it_runs(
    tmp_path: Path,
) -> None:
    made, ports = ports_failing(tmp_path, [unavailable(0)])

    async def scenario() -> None:
        await made.say(coding_chat("n1", "sess-a"))
        await made.work_until(lambda: bool(made.phone.sent), most_s=3600)

    asyncio.run(scenario())
    # Tried again once the first wait was over, and then the run went on.
    (gap,) = gaps(ports.tried_at)
    assert RETRY_AFTER[0].total_seconds() <= gap <= RETRY_AFTER[0].total_seconds() + 15
    assert [out.text for out in made.phone.sent] == [
        passed_in_copy("Done in the copy.", ONE)
    ]


def test_a_copy_s_tools_never_had_close_the_session_saying_why(tmp_path: Path) -> None:
    made, ports = ports_failing(tmp_path, [unavailable(n) for n in range(5)])

    async def scenario() -> None:
        await made.say(coding_chat("n1", "sess-a"))
        await made.work_until(lambda: bool(made.phone.sent), most_s=3 * 3600)

    asyncio.run(scenario())
    assert len(ports.tried_at) == 4
    assert notices(made) == [refusal("Made-up fault 3.")]
    assert asyncio.run(made.loop.inbox.pending()) == ()


def test_a_message_does_not_cut_a_retry_wait_short(tmp_path: Path) -> None:
    made, workspace = failing_service(tmp_path, [unavailable(0)])

    async def scenario() -> None:
        await made.say(coding_chat("n1", "sess-a"))
        await made.work_until(lambda: bool(workspace.tried_at), most_s=60)
        await made.say(chat("n2", "sess-a", "telegram", AT_2))
        await made.work_until(lambda: bool(made.phone.sent), most_s=3600)

    asyncio.run(scenario())
    (first, second) = workspace.tried_at
    assert second - first >= RETRY_AFTER[0].total_seconds()
    # Once made, the copy ran the session's run, which took both messages.
    assert [out.text for out in made.phone.sent] == [
        passed_in_copy("Done in the copy.", ONE)
    ]
    assert notices(made) == []


def test_a_create_that_works_again_starts_the_count_afresh(tmp_path: Path) -> None:
    faults = [unavailable(0), unavailable(1), unavailable(2)]
    made, workspace = failing_service(tmp_path, faults)

    async def scenario() -> None:
        await made.say(coding_chat("n1", "sess-a"))
        await made.work_until(lambda: bool(made.phone.sent), most_s=3 * 3600)
        # Three faults more, one at each try of the next message.
        workspace.failures.extend([unavailable(3), unavailable(4), unavailable(5)])
        at = utc_text(made.loop.clock.now())
        await made.say(chat("n2", "sess-a", "telegram", at))
        await made.work_until(lambda: len(made.phone.sent) >= 2, most_s=3 * 3600)

    asyncio.run(scenario())
    assert len(workspace.tried_at) == 8
    assert notices(made) == []
    assert [out.text for out in made.phone.sent] == [
        passed_in_copy("Done in the copy.", ONE)
    ] * 2


def conflict(message: str) -> Failure:
    return Failure(kind="conflict", effect="none", message=message, source="t")


def test_a_session_whose_copy_is_gone_is_told_once_and_closed(tmp_path: Path) -> None:
    made, workspace = failing_service(tmp_path, [])

    async def scenario() -> None:
        await made.say(coding_chat("n1", "sess-a"))
        await made.work_until(lambda: bool(made.phone.sent))
        workspace.failures.append(conflict("Made-up gone."))
        for native_id in ("n2", "n3"):
            at = utc_text(made.loop.clock.now())
            await made.say(chat(native_id, "sess-a", "telegram", at))
            await made.work_until(lambda: False, most_s=60)

    asyncio.run(scenario())
    # The closed session asks for its copy no more: the third message is
    # used up with no create, and you are told it was not read.
    assert len(workspace.tried_at) == 2
    assert notices(made) == [refusal("Made-up gone."), TURNED_AWAY]
    assert asyncio.run(made.loop.inbox.pending()) == ()
    assert len(runs_started(asyncio.run(made.events("sess-a")))) == 1


def test_a_copy_that_needs_your_sign_in_is_not_tried_again(tmp_path: Path) -> None:
    signed_out = Failure("needs_user", "none", "Made-up sign-in needed.", "t")
    made, workspace = failing_service(tmp_path, [signed_out])

    async def scenario() -> None:
        await made.say(coding_chat("n1", "sess-a"))
        await made.work_until(lambda: bool(notices(made)))

    asyncio.run(scenario())
    assert len(workspace.tried_at) == 1
    assert notices(made) == [refusal("Made-up sign-in needed.")]


def closing(message: str) -> str:
    return (
        f"This coding run ended, as its session cannot work in its copy: {message}"
        " It takes no more messages: start a new session."
    )


def yes_to(made: Service, session_id: str, native_id: str = "p1") -> Inbound:
    question = made.questions.of(session_id)
    assert question is not None and question.approval is not None
    return dataclasses.replace(
        chat(native_id, session_id, "telegram", utc_text(made.loop.clock.now())),
        kind="approval_answer",
        approval_id=question.approval.approval_id,
        answer="yes",
    )


def stop_of(native_id: str, session_id: str, at: str) -> Inbound:
    return dataclasses.replace(
        chat(native_id, session_id, "telegram", at),
        kind="command",
        text="stop",
        command="stop",
    )


def asking_service(
    tmp_path: Path, failures: list[Failure]
) -> tuple[Service, FailingWorkspace, Scene]:
    """A service whose copy's run asks for a yes before its put."""
    clock = JumpingClock()
    scene = scene_of(asks(put("notes", "made-up")), clock=clock)
    workspace = FailingWorkspace(tmp_path / "copies", failures, clock)
    ports = CopyPorts(scene.loop.deps)
    made = Service(
        scene.loop, spec=ASKING, coding=parts_of(workspace), copies=copies_of(ports)
    )
    return made, workspace, scene


async def waiting(made: Service, session_id: str = "sess-a") -> None:
    """Start a coding run in the copy and work until it waits for its yes."""
    await made.say(coding_chat("n1", session_id))
    await made.work_until(lambda: bool(made.ready.parked) and bool(made.phone.sent))


def ends_of(events: tuple[Event, ...]) -> list[tuple[JsonValue, JsonValue]]:
    return [
        (event.payload["reason"], event.payload["detail"])
        for event in events
        if event.type == RUN_END
    ]


def test_a_waiting_run_whose_copy_is_gone_ends_and_frees_the_others(
    tmp_path: Path,
) -> None:
    made, workspace, scene = asking_service(tmp_path, [])

    async def scenario() -> None:
        await waiting(made)
        await made.say(coding_chat("n2", "sess-b", AT_2))
        await made.work_until(lambda: False, most_s=60)
        # The copy goes while its run waits, and the yes comes after.
        assert await workspace.discard(ONE) is None
        await made.say(yes_to(made, "sess-a"))
        await made.work_until(lambda: False, most_s=120)
        # The run's end closed its session: a later message is used up
        # with no create, and you are not told twice.
        tried = len(workspace.tried_at)
        await made.say(
            chat("n3", "sess-a", "telegram", utc_text(made.loop.clock.now()))
        )
        await made.work_until(lambda: False, most_s=60)
        assert len(workspace.tried_at) == tried

    asyncio.run(scenario())
    first = asyncio.run(made.events("sess-a"))
    assert ends_of(first) == [("failed", "workspace")]
    gone = "Workspace w1111111111111111 was discarded."
    assert said(made, closing(gone)) == 1
    # A copy that is gone cannot be saved, and the save says why.
    assert (
        last_save(first).payload["failed"]
        == "Workspace w1111111111111111 is not ready."
    )
    # Its question is closed, the call never ran, and the press started nothing.
    assert made.questions.of("sess-a") is None
    assert scene.world.texts == {}
    assert len(runs_started(first)) == 1
    # The other session no longer waits: it is told, and nothing is left.
    assert asyncio.run(made.loop.inbox.pending()) == ()
    assert runs_started(asyncio.run(made.events("sess-b"))) == []
    assert notices(made).count(refusal(gone)) == 1
    assert made.ready.parked == {}


def test_four_failed_creates_end_an_open_run_and_close_its_session(
    tmp_path: Path,
) -> None:
    made, workspace, _ = asking_service(tmp_path, [])

    async def scenario() -> None:
        await waiting(made)
        workspace.failures.extend(unavailable(n) for n in range(4))
        await made.say(yes_to(made, "sess-a"))
        ended = closing("Made-up fault 3.")
        await made.work_until(lambda: said(made, ended) > 0, most_s=3600)
        await made.say(
            chat("n2", "sess-a", "telegram", utc_text(made.loop.clock.now()))
        )
        await made.work_until(lambda: False, most_s=60)

    asyncio.run(scenario())
    # One create made the copy, and four failed: the message after them
    # asked for none, and started no second run.
    assert len(workspace.tried_at) == 5
    events = asyncio.run(made.events("sess-a"))
    assert ends_of(events) == [("failed", "workspace")]
    assert len(runs_started(events)) == 1
    assert said(made, closing("Made-up fault 3.")) == 1
    # No notice says the session cannot have its copy, as its run's end
    # said so: only that the message after it was not read.
    told = [text for text in notices(made) if text.startswith("This coding session")]
    assert told == [TURNED_AWAY]
    assert asyncio.run(made.loop.inbox.pending()) == ()


def test_a_stop_ends_a_run_whose_copy_is_retried_at_once(tmp_path: Path) -> None:
    made, workspace, _ = asking_service(tmp_path, [])

    async def scenario() -> float:
        await waiting(made)
        # A create for the stop would fail too, and hold it back.
        workspace.failures.extend([unavailable(0), unavailable(1)])
        await made.say(yes_to(made, "sess-a"))
        await made.work_until(lambda: len(workspace.tried_at) == 2, most_s=60)
        sent_at = made.loop.clock.monotonic()
        await made.say(stop_of("s1", "sess-a", utc_text(made.loop.clock.now())))
        await made.work_until(lambda: said(made, "Stopped.") > 0, most_s=600)
        # The stop was used up with the run's end.
        pending = await made.loop.inbox.pending()
        assert not isinstance(pending, Failure)
        assert "s1" not in [row.inbound.native_id for row in pending]
        return made.loop.clock.monotonic() - sent_at

    took = asyncio.run(scenario())
    # The stop was not held back by the wait for the next try, and asked
    # for no copy.
    assert took < RETRY_AFTER[0].total_seconds()
    events = asyncio.run(made.events("sess-a"))
    assert ends_of(events) == [("cancelled", "")]
    # The copy is still there, and the run that ends with no turn in it
    # saves it first, as every run in a copy ends.
    saved = last_save(events)
    assert saved.payload["commit"] is not None
    assert ends_with_a_save(events)


def test_a_changed_message_ends_a_run_whose_copy_is_retried_as_a_stop_does(
    tmp_path: Path,
) -> None:
    made, workspace, _ = asking_service(tmp_path, [])

    async def scenario() -> float:
        await waiting(made)
        workspace.failures.append(unavailable(0))
        await made.say(yes_to(made, "sess-a"))
        await made.work_until(lambda: len(workspace.tried_at) == 2, most_s=60)
        events = await made.events("sess-a")
        first = next(event for event in events if event.type == "user_message")
        clock = made.loop.clock
        sent_at = clock.monotonic()
        edit = chat("n2", "sess-a", "telegram", utc_text(clock.now()))
        await made.say(dataclasses.replace(edit, replaces=first.event_id))
        await made.work_until(lambda: said(made, "Stopped.") > 0, most_s=600)
        return clock.monotonic() - sent_at

    took = asyncio.run(scenario())
    assert took < RETRY_AFTER[0].total_seconds()
    events = asyncio.run(made.events("sess-a"))
    assert ends_of(events)[0] == ("cancelled", "")


def last_save(events: tuple[Event, ...]) -> Event:
    return [event for event in events if event.type == "workspace_saved"][-1]


def test_a_run_ended_while_coding_is_off_keeps_a_save_saying_why(
    tmp_path: Path,
) -> None:
    made, _, scene = asking_service(tmp_path, [])

    async def scenario() -> None:
        await waiting(made)
        # The service starts again with no [code] table, and a message
        # comes for the waiting run.
        after = Service(scene.loop, spec=ASKING)
        assert await after.worker.mark_unfinished() is None
        now = utc_text(scene.loop.clock.now())
        await after.say(chat("n2", "sess-a", "telegram", now))
        await after.work_until(lambda: False, most_s=60)

    asyncio.run(scenario())
    events = asyncio.run(scene.loop.events("sess-a"))
    assert ends_of(events) == [("failed", "workspace")]
    saved = last_save(events).payload
    assert saved["failed"] == "Coding is off, so the copy could not be saved."
    assert saved["commit"] is None
    assert ends_with_a_save(events)


def test_a_run_whose_started_read_lost_its_copy_ends_with_the_read_cut_off(
    tmp_path: Path,
) -> None:
    started = asyncio.Event()

    async def hang(arguments: JsonObject) -> ToolResult:
        del arguments
        started.set()
        await asyncio.Event().wait()
        raise AssertionError("never reached")

    slow = ScriptedTool(ToolSpec("slow", "Take a long time.", OBJECT), hang)
    call = ToolCallPart(id="s1", name="slow", arguments={})
    model = ModelByRequest(in_order(asks(call), DONE, DONE))
    loop = in_memory(model, JumpingClock(), ScriptedTools([slow]))
    workspace = InMemoryWorkspace(tmp_path / "copies", REPOS, {"shop": CODE_RULES})
    parts = parts_of(workspace)
    copies = copies_of(CopyPorts(loop.deps))

    async def scenario() -> Service:
        before = Service(loop, coding=parts, copies=copies)
        await before.say(coding_chat("n1", "sess-a"))
        # A kill while the call runs: the worker is cancelled mid-call.
        await before.work_until(started.is_set)
        assert await workspace.discard(ONE) is None
        after = Service(loop, coding=parts, copies=copies)
        assert await after.worker.mark_unfinished() is None
        await after.work_until(lambda: bool(after.phone.sent), most_s=60)
        return after

    after = asyncio.run(scenario())
    events = asyncio.run(loop.events("sess-a"))
    assert ends_of(events) == [("failed", "workspace")]
    (result,) = results(events)
    assert result["harness"] == "interrupted"
    # The copy is saved after the call's answer, before the run's end.
    assert ends_with_a_save(events)
    gone = "Workspace w1111111111111111 was discarded."
    assert said(after, closing(gone)) == len(notices(after)) == 1


@pytest.mark.parametrize("marked", [False, True])
def test_a_run_whose_started_change_lost_its_copy_ends_with_it_unknown(
    tmp_path: Path, marked: bool
) -> None:
    slow = ToolCallPart(
        id="c1", name="slow_put", arguments={"name": "notes", "text": "made-up"}
    )
    clock = JumpingClock()
    scene = scene_of(asks(slow), clock=clock)
    workspace = InMemoryWorkspace(tmp_path / "copies", REPOS, {"shop": CODE_RULES})
    parts = parts_of(workspace)
    copies = copies_of(CopyPorts(scene.loop.deps))

    async def scenario() -> None:
        before = Service(scene.loop, coding=parts, copies=copies)
        await before.say(coding_chat("n1", "sess-a"))
        # A kill once the change started: its row says intended.
        await before.work_until(lambda: bool(scene.world.started))
        if marked:
            # A kill after its row was marked unknown, before its result.
            (cut,) = scene.rows.values()
            output: JsonObject = {"reason": "interrupted", "still_running": False}
            unknown = EffectResult("unknown", output)
            assert await scene.loop.ledger.finish(cut.effect_id, unknown) is None
        assert await workspace.discard(ONE) is None
        # The restart's tools are new, so a check of the change would answer.
        scene.loop.tools = WorldTools(scene.world, clock)
        restarted = parts_of(workspace)
        again = copies_of(CopyPorts(scene.loop.deps))
        after = Service(scene.loop, coding=restarted, copies=again)
        assert await after.worker.mark_unfinished() is None
        await after.work_until(lambda: bool(after.phone.sent), most_s=60)

    asyncio.run(scenario())
    events = asyncio.run(scene.loop.events("sess-a"))
    assert ends_of(events) == [("failed", "workspace")]
    (result,) = results(events)
    assert result["harness"] == "interrupted"
    # The copy is saved after the call's answer, before the run's end.
    assert ends_with_a_save(events)
    assert str(result["text"]).endswith(
        "Its outcome is unknown: it may have finished, partly run, or not run at all."
    )
    # No check looked at the work folder for it, and it was not made again.
    (row,) = scene.rows.values()
    assert row.state == "unknown"
    assert scene.world.changed == []


def test_a_run_cut_off_in_a_sub_run_ends_with_its_child_stopped(
    tmp_path: Path,
) -> None:
    started = asyncio.Event()

    async def hang(arguments: JsonObject) -> ToolResult:
        del arguments
        started.set()
        await asyncio.Event().wait()
        raise AssertionError("never reached")

    clock = JumpingClock()
    loop = in_memory(ModelByRequest(by_run(PARENT_TURNS, CHILD_TURNS)), clock)
    children = Children(tools=ScriptedTools([ScriptedTool(OPEN_SPEC, hang)]))
    in_copy = dataclasses.replace(loop.deps, child_tools=children.map())
    workspace = FailingWorkspace(tmp_path / "copies", [], clock)
    parts = parts_of(workspace)
    copies = copies_of(CopyPorts(in_copy))

    async def scenario() -> TurnEnd | HeldBack | CodingTurn | Failure | None:
        before = Service(loop, spec=PARENT_SPEC, coding=parts, copies=copies)
        await before.say(coding_chat("n1", "sess-a"))
        # A kill while the child's call runs.
        await before.work_until(started.is_set)
        workspace.failures.append(conflict("Made-up gone."))
        # The parent's turn after the restart, with no turn of the child's
        # own before it.
        starts = CodingStarts(parts, ReadySessions())
        events = await loop.events("sess-a")
        return await starts.turn_of(
            "sess-a", events, (), PARENT_SPEC, loop.deps, copies
        )

    turned = asyncio.run(scenario())
    assert isinstance(turned, TurnEnd)
    events = asyncio.run(loop.events("sess-a"))
    assert ends_of(events) == [("failed", "workspace")]
    # The child was stopped on tools that are gone, and its report answered
    # the parent's call, so no call is left open in either.
    (result,) = results(events)
    sub_run = result["sub_run"]
    assert isinstance(sub_run, dict)
    assert (sub_run["reason"], sub_run["detail"]) == ("cancelled", "tools_gone")
    assert SUB_RUN_TOOLS_GONE in str(result["text"])
    child = asyncio.run(loop.events(str(sub_run["child"])))
    assert ends_of(child) == [("cancelled", "")]


def test_a_pending_undo_with_no_message_is_carried_in_the_copy(
    tmp_path: Path,
) -> None:
    loop = in_memory(ModelByRequest(in_order(*[DONE] * 10)), JumpingClock())
    workspace = InMemoryWorkspace(tmp_path / "copies", REPOS, {"shop": CODE_RULES})
    parts = parts_of(workspace)
    copies = copies_of(CopyPorts(loop.deps))
    plan = {"sha256": "a" * 64, "size": 1, "media_type": "application/json"}
    shapes: list[tuple[str, JsonObject, str | None]] = [
        (SESSION_STARTED, {"channel": "telegram"}, None),
        (RUN_STARTED, STARTED, "r1"),
        (RUN_END, {"reason": "done", "detail": ""}, "r1"),
        (UNDO_PLANNED, {"plan": plan, "plan_hash": "b" * 64}, None),
    ]
    at = utc_text(loop.clock.now())

    async def scenario(
        session_id: str, shapes: list[tuple[str, JsonObject, str | None]]
    ) -> tuple[object, dict[str, str]]:
        saved = tuple(
            NewEvent(kind, READ_VERSION.get(kind, 1), payload, at, run_id=run_id)
            for kind, payload, run_id in shapes
        )
        assert not isinstance(await loop.log.append(session_id, saved, 0), Failure)
        events = await loop.events(session_id)
        starts = CodingStarts(parts, ReadySessions())
        turn = await starts.turn_of(session_id, events, (), SPEC, loop.deps, copies)
        return turn, starts.holders()

    # The undo puts back the copy's files, so its turn is in the copy. No
    # run is open, so the copy is held by none.
    turn, holders = asyncio.run(scenario("sess-a", shapes))
    assert isinstance(turn, CodingTurn)
    assert holders == {}
    # A turn of a run still open holds the copy from its start.
    turn, holders = asyncio.run(scenario("sess-b", shapes[:2]))
    assert isinstance(turn, CodingTurn)
    assert holders == {ASK.workspace_id: "sess-b"}


def test_a_stop_waits_while_a_whole_reply_needs_its_copy(tmp_path: Path) -> None:
    clock = JumpingClock()
    loop = in_memory(ModelByRequest(in_order(*[DONE] * 10)), clock)
    workspace = FailingWorkspace(
        tmp_path / "copies", [unavailable(n) for n in range(3)], clock
    )
    made = Service(
        loop, coding=parts_of(workspace), copies=copies_of(CopyPorts(loop.deps))
    )
    whole = TextPart(text="Made-up answer.")
    shapes: list[tuple[str, JsonObject, int | None]] = [
        (SESSION_STARTED, {"channel": "telegram"}, None),
        (RUN_STARTED, STARTED, None),
        ("model_request", {"deadline_ms": 600_000}, 1),
        ("model_response", reply_payload((whole,), "end", USAGE, None, None), 1),
    ]

    async def scenario() -> None:
        # A kill after the reply was whole, before its check.
        at = utc_text(clock.now())
        saved = tuple(
            NewEvent(
                kind,
                READ_VERSION.get(kind, 1),
                payload,
                at,
                run_id=None if kind == SESSION_STARTED else "r1",
                step=step,
            )
            for kind, payload, step in shapes
        )
        assert not isinstance(await loop.log.append("sess-a", saved, 0), Failure)
        assert await made.worker.mark_unfinished() is None
        await made.work_until(lambda: len(workspace.tried_at) == 1, most_s=60)
        await made.say(stop_of("x1", "sess-a", utc_text(clock.now())))
        await made.work_until(lambda: False, most_s=40)

    asyncio.run(scenario())
    # The reply is carried to its end in the copy, so the stop waits.
    assert ends_of(asyncio.run(loop.events("sess-a"))) == []
    assert len(workspace.tried_at) == 1


def test_a_run_shown_working_then_ended_with_no_copy_shows_its_end(
    tmp_path: Path,
) -> None:
    clock = JumpingClock()
    note = ToolCallPart(id="c1", name="note", arguments={"n": 1})
    tools = Joined(WorldTools(MadeUpWorld(texts={}), clock), note_tools(clock, 30))
    played = in_order(asks(note), asks(put("notes", "made-up", "c2")), DONE, DONE)
    loop = in_memory(ModelByRequest(played), clock, tools)
    workspace = InMemoryWorkspace(tmp_path / "copies", REPOS, {"shop": CODE_RULES})
    made = Service(
        loop,
        spec=ASKING,
        coding=parts_of(workspace),
        copies=copies_of(CopyPorts(loop.deps)),
    )

    async def scenario() -> list[str]:
        await waiting(made)
        before = [text for _, text in made.phone.progress]
        assert await workspace.discard(ONE) is None
        await made.say(yes_to(made, "sess-a"))
        await made.work_until(
            lambda: not made.phone.progress[-1][1].startswith("Working: "), most_s=60
        )
        return before

    before = asyncio.run(scenario())
    assert before and all(line.startswith("Working: ") for line in before)
    lines = [text for _, text in made.phone.progress]
    assert lines[-1].startswith("Finished at ")
    assert len({run_id for run_id, _ in made.phone.progress}) == 1


def test_a_kill_between_the_two_writes_of_the_end_ends_the_run_once(
    tmp_path: Path,
) -> None:
    made, workspace, _ = asking_service(tmp_path, [])

    async def scenario() -> None:
        await waiting(made)
        assert await workspace.discard(ONE) is None
        # The end batch was saved, and a kill came before the run's end.
        view = view_of(await made.events("sess-a"))
        assert not isinstance(view, Failure)
        move = EndRun("failed", "workspace", "notice", "This coding run ended: x.")
        assert await end_run("sess-a", view, move, None, made.loop.deps) is None
        await made.say(chat("n2", "sess-a", "telegram", AT_2))
        await made.work_until(lambda: False, most_s=60)

    asyncio.run(scenario())
    events = asyncio.run(made.events("sess-a"))
    assert types_of(events).count("reply_ready") == 1
    assert types_of(events).count(RUN_END) == 1
    # Its end needed no copy, so none was asked for.
    assert len(workspace.tried_at) == 1


def test_a_message_saved_by_a_cut_off_run_is_routed_to_its_own_place(
    tmp_path: Path,
) -> None:
    clock = JumpingClock()
    loop = in_memory(ModelByRequest(in_order(*[DONE] * 10)), clock)
    workspace = FailingWorkspace(tmp_path / "copies", [conflict("Made-up.")], clock)
    made = Service(
        loop, coding=parts_of(workspace), copies=copies_of(CopyPorts(loop.deps))
    )
    row = coding_chat("n1", "sess-a")

    async def scenario() -> tuple[int, int]:
        accepted = await loop.inbox.accept(row)
        assert not isinstance(accepted, Failure)
        # A kill after the run's first batch, before its row was marked.
        at = utc_text(clock.now())
        message = NewEvent(
            USER_MESSAGE,
            READ_VERSION.get(USER_MESSAGE, 1),
            user_message_payload(row),
            at,
            run_id="r1",
            event_id=inbound_event_id(row.channel, row.native_id),
        )
        payload = STARTED
        batch = (
            NewEvent(
                SESSION_STARTED,
                READ_VERSION[SESSION_STARTED],
                {"channel": "telegram", "mode": None},
                at,
            ),
            NewEvent(
                RUN_STARTED, READ_VERSION.get(RUN_STARTED, 1), payload, at, run_id="r1"
            ),
            message,
        )
        saved = await loop.log.append("sess-a", batch, 0)
        assert not isinstance(saved, Failure)
        assert await made.worker.mark_unfinished() is None
        await made.work_until(lambda: False, most_s=60)
        return accepted.inbox_id, saved

    inbox_id, saved_at = asyncio.run(scenario())
    assert asyncio.run(loop.inbox.pending()) == ()
    # Routed where its message is, and not to the run's end.
    assert asyncio.run(loop.inbox.mark_routed(inbox_id, "sess-a", saved_at)) is None


class EnqueueFailsOnce(FailingOutbox):
    """An outbox whose first enqueue fails, as a kill there would leave it."""

    def __init__(self, inner: Outbox) -> None:
        super().__init__(inner)
        self.failed = False

    async def enqueue(self, out: Outbound) -> None | Failure:
        if self.failed:
            return await self.inner.enqueue(out)
        self.failed = True
        return self.failure


def test_a_notice_that_fails_leaves_the_rows_for_the_next_try() -> None:
    loop = in_memory(ModelByRequest(in_order(*[DONE] * 10)), JumpingClock())
    loop.outbox = EnqueueFailsOnce(loop.outbox)  # type: ignore[assignment]

    async def scenario() -> Service:
        before = Service(loop)
        await before.say(coding_chat("n1", "sess-a"))
        failed = await asyncio.wait_for(before.worker.run(), 5)
        assert isinstance(failed, Failure)
        after = Service(loop)
        await after.work_until(lambda: bool(after.phone.sent), most_s=60)
        return after

    after = asyncio.run(scenario())
    assert notices(after) == [
        refusal("The settings have no [code] table, so no copy can be made.")
    ]
    assert asyncio.run(loop.inbox.pending()) == ()


def test_a_press_left_after_a_stop_asks_for_no_copy(tmp_path: Path) -> None:
    made, workspace, _ = asking_service(tmp_path, [])

    async def scenario() -> None:
        await waiting(made)
        workspace.failures.extend(unavailable(n) for n in range(20))
        await made.say(yes_to(made, "sess-a"))
        await made.work_until(lambda: len(workspace.tried_at) == 2, most_s=60)
        await made.say(stop_of("s1", "sess-a", utc_text(made.loop.clock.now())))
        await made.work_until(lambda: said(made, "Stopped.") > 0, most_s=600)
        await made.work_until(lambda: False, most_s=2400)

    asyncio.run(scenario())
    # The yes that was left starts no run, so it was used up with no create,
    # and the session the stop ended was not closed by the outage.
    assert len(workspace.tried_at) == 2
    assert asyncio.run(made.loop.inbox.pending()) == ()
    assert not any("takes no more messages" in text for text in notices(made))


def test_a_stop_waits_while_a_started_call_needs_its_copy(tmp_path: Path) -> None:
    started = asyncio.Event()

    async def hang(arguments: JsonObject) -> ToolResult:
        del arguments
        started.set()
        await asyncio.Event().wait()
        raise AssertionError("never reached")

    slow = ScriptedTool(ToolSpec("slow", "Take a long time.", OBJECT), hang)
    call = ToolCallPart(id="s1", name="slow", arguments={})
    clock = JumpingClock()
    loop = in_memory(ModelByRequest(in_order(asks(call), DONE, DONE)), clock)
    loop.tools = ScriptedTools([slow])
    workspace = FailingWorkspace(tmp_path / "copies", [], clock)
    parts = parts_of(workspace)
    copies = copies_of(CopyPorts(loop.deps))

    async def scenario() -> None:
        before = Service(loop, coding=parts, copies=copies)
        await before.say(coding_chat("n1", "sess-a"))
        await before.work_until(started.is_set)
        workspace.failures.extend(unavailable(n) for n in range(3))
        after = Service(loop, coding=parts, copies=copies)
        assert await after.worker.mark_unfinished() is None
        await after.work_until(lambda: len(workspace.tried_at) == 2, most_s=60)
        await after.say(stop_of("x1", "sess-a", utc_text(clock.now())))
        await after.work_until(lambda: False, most_s=40)

    asyncio.run(scenario())
    # The read is settled in its copy once the copy can be had, so the
    # stop waits for the next try.
    assert ends_of(asyncio.run(loop.events("sess-a"))) == []
    assert len(workspace.tried_at) == 2


def test_a_run_its_copy_turned_away_names_the_tests_on_its_last_save(
    tmp_path: Path,
) -> None:
    clock = JumpingClock()
    workspace = FailingWorkspace(tmp_path / "copies", [], clock)
    report = PASSED
    coding = CodingTools(
        workspace, InMemoryTestRunner(lambda job: report), ONE, CODE_RULES, 30_000, None
    )
    tools = JoinedTools(WorldTools(MadeUpWorld(texts={}), clock), coding)
    tests = ToolCallPart(id="t1", name="run_tests", arguments={})
    played = in_order(asks(tests), asks(put("notes", "made-up", "c2")), DONE)
    loop = in_memory(ModelByRequest(played), clock, tools)
    made = Service(
        loop,
        spec=ASKING,
        coding=parts_of(workspace),
        copies=copies_of(CopyPorts(loop.deps)),
    )

    async def scenario() -> None:
        await waiting(made)
        # The copy cannot be had again, so the run ends with no turn in it.
        workspace.failures.extend(unavailable(n) for n in range(4))
        await made.say(yes_to(made, "sess-a"))
        ended = closing("Made-up fault 3.")
        await made.work_until(lambda: said(made, ended) > 0, most_s=3600)

    asyncio.run(scenario())
    events = asyncio.run(made.events("sess-a"))
    assert ends_of(events) == [("failed", "workspace")]
    (ready,) = [event for event in events if event.type == "reply_ready"]
    text = ready.payload["text"]
    assert isinstance(text, str)
    assert text.endswith(
        f"[Workspace {ONE}: 0 files, +0 -0. Tests: pass on this snapshot.]"
    )
    # What the app is told of the run holds the same result.
    folded = new_fold("sess-a", Outside())
    for event in events:
        folded = fold(folded, event).fold
    assert folded.run is not None and folded.run.tests is not None
    assert folded.run.tests.outcome == "pass"


def test_a_turn_that_found_nothing_to_run_frees_its_copy(tmp_path: Path) -> None:
    # A job's wake test that finds nothing new uses its brief up, and the
    # turn that took the copy for it ends with no run and no end.
    loop = in_memory(ModelByRequest(in_order(DONE)), JumpingClock())
    workspace = InMemoryWorkspace(tmp_path / "copies", REPOS, {"shop": CODE_RULES})
    starts = CodingStarts(parts_of(workspace), ReadySessions())
    at = utc_text(loop.clock.now())
    saved = (
        NewEvent(
            SESSION_STARTED,
            READ_VERSION[SESSION_STARTED],
            {"channel": "telegram", "mode": None},
            at,
        ),
        NewEvent(RUN_STARTED, READ_VERSION[RUN_STARTED], STARTED, at, run_id="r1"),
    )
    assert not isinstance(asyncio.run(loop.log.append("sess-a", saved, 0)), Failure)
    starts.note_open("sess-a", asyncio.run(loop.events("sess-a")))
    assert starts.holders() == {ASK.workspace_id: "sess-a"}
    starts.after_turn("sess-a", None)
    assert starts.holders() == {}
