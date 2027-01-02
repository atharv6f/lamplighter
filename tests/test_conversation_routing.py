"""The routing of a chat message to its session, and the commands handled before it."""

import asyncio
import dataclasses
from collections.abc import AsyncGenerator, Awaitable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import pytest

from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.core.conversation_routing import OpenQuestion, RouteDeps, route
from lamplighter.core.intake import (
    CODE_USAGE,
    NEW_SESSION,
    NO_REPOSITORY,
    NOT_OPEN,
    REVIEW_USAGE,
    ChatIntake,
    run_safe_intake,
    take_from_chat,
)
from lamplighter.core.running_sessions import RunningSessions
from lamplighter.core.session_roots import SessionRoots
from lamplighter.ports import (
    ApprovalAsk,
    DeliveryReceipt,
    Failure,
    Inbound,
    Outbound,
    PullAsk,
    Sender,
    WorkspaceAsk,
    WorkspaceRequest,
    approval_code,
    out_id_for,
    service_session_id,
    session_id_for,
    session_workspace_id,
)
from tests.contract.stores import KINDS, Stores
from tests.fake_clock import FakeClock
from tests.no_local_main import starts_elsewhere
from tests.no_pairing import no_pairing

type Kind = Literal["message", "command", "approval_answer"]

CHANNEL = "telegram"
CHAT = "chat:5550123"
AT = "2026-11-26T07:35:12.345Z"
QUESTION_SESSION = "sess-question"
JOB_SESSION = "sess-job"
APPROVAL = "0123456789abcdef"


def chat(
    native_id: str,
    text: str = "Hello.",
    kind: Kind = "message",
    reply_to: str | None = None,
    **more: Any,
) -> Inbound:
    return Inbound(
        channel=CHANNEL,
        native_id=native_id,
        conversation=CHAT,
        sender=Sender(id="5550123", verified=True),
        kind=kind,
        text=text,
        sent_at=AT,
        received_at=AT,
        reply_to=reply_to,
        **more,
    )


def press(native_id: str, approval_id: str = APPROVAL) -> Inbound:
    return chat(native_id, "", "approval_answer", approval_id=approval_id, answer="yes")


def command(native_id: str, name: str, reply_to: str | None = None) -> Inbound:
    return chat(native_id, f"/{name}", "command", reply_to=reply_to, command=name)


def ask(approval_id: str = APPROVAL, needs_code: bool = True) -> ApprovalAsk:
    return ApprovalAsk(
        approval_id=approval_id,
        summary="Delete a made-up file?",
        code_reason="cannot_undo" if needs_code else None,
        expires_at="2026-11-26T08:35:12.345Z",
    )


@dataclass
class Setting:
    """The stores, and what the worker would say about open questions and its run."""

    stores: Stores
    questions: list[OpenQuestion] = field(default_factory=lambda: [])
    working: dict[str, tuple[str, ...]] = field(default_factory=lambda: {})
    # The channel each moved session's messages go to now.
    moved: dict[str, str] = field(default_factory=lambda: {})

    def __post_init__(self) -> None:
        self.outbox = self.stores.outbox()
        self.inbox = self.stores.inbox()
        self.conversations = self.stores.conversations()

    def deps(self) -> RouteDeps:
        return RouteDeps(
            outbox=self.outbox,
            inbox=self.inbox,
            conversations=self.conversations,
            open_questions=lambda: self.questions,
            working_for=lambda channel: self.working.get(channel, ()),
            channel_of=self.channel_of,
        )

    async def channel_of(self, session_id: str) -> str | None:
        # Where a question was asked, unless its session moved since.
        asked = [q.channel for q in self.questions if q.root == session_id]
        return self.moved.get(session_id, asked[0] if asked else None)


@pytest.fixture(params=["in_memory", "sqlite"])
def setting(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Setting]:
    stores = KINDS[request.param].make(tmp_path, FakeClock())
    yield Setting(stores)
    stores.close()


def routed_to(setting: Setting, inbound: Inbound) -> str | None:
    async def scenario() -> str | None:
        found = await route(inbound, setting.deps())
        assert not isinstance(found, Failure), found
        if found is None:
            return None
        assert dataclasses.replace(found, conversation=inbound.conversation) == inbound
        return found.conversation

    return asyncio.run(scenario())


def run(step: Awaitable[Any]) -> Any:
    async def scenario() -> Any:
        return await step

    return asyncio.run(scenario())


async def a_question_shown(setting: Setting, approval_id: str = APPROVAL) -> None:
    out = Outbound(
        out_id=out_id_for(QUESTION_SESSION, int(approval_id[-4:], 16)),
        session_id=QUESTION_SESSION,
        kind="approval_request",
        text="Delete a made-up file?",
        approval=ask(approval_id),
    )
    assert await setting.outbox.enqueue(out) is None


async def a_reply_shown(setting: Setting, session: str, native_id: str) -> None:
    out = Outbound(
        out_id=out_id_for(session, int(native_id.rsplit(":", 1)[1])),
        session_id=session,
        kind="reply",
        text="Hi.",
    )
    receipt = DeliveryReceipt(at=AT, channel=CHANNEL, native_ids=(native_id,))
    assert await setting.outbox.enqueue(out) is None
    assert await setting.outbox.start_send(out.out_id) is None
    assert await setting.outbox.mark_sent(out.out_id, receipt) is None


async def a_message_saved(setting: Setting, session: str, native_id: str) -> None:
    saved = await setting.inbox.accept(
        dataclasses.replace(chat(native_id), conversation=session)
    )
    assert not isinstance(saved, Failure)


async def current_is(setting: Setting, session: str) -> None:
    assert await setting.conversations.set_current(CHANNEL, CHAT, session) is None


# A press of a question.


def test_a_press_goes_to_the_session_of_its_question(setting: Setting) -> None:
    run(a_question_shown(setting))
    run(current_is(setting, "sess-current"))
    assert routed_to(setting, press("c:p1")) == QUESTION_SESSION


def test_a_press_goes_by_its_question_not_by_the_message_pressed(
    setting: Setting,
) -> None:
    run(a_question_shown(setting))
    run(a_reply_shown(setting, "sess-other", "m:5550123:70"))
    pressed = dataclasses.replace(press("c:p1"), reply_to="m:5550123:70")
    assert routed_to(setting, pressed) == QUESTION_SESSION


def test_a_press_of_a_question_never_asked_is_dropped(setting: Setting) -> None:
    run(current_is(setting, "sess-current"))
    assert routed_to(setting, press("c:p1", approval_id="fedcba9876543210")) is None


# A typed code.


def test_a_typed_code_goes_to_its_questions_session_even_a_jobs(
    setting: Setting,
) -> None:
    setting.questions.append(OpenQuestion(CHANNEL, JOB_SESSION, ask(), JOB_SESSION))
    run(current_is(setting, "sess-current"))
    code = approval_code(APPROVAL)
    assert routed_to(setting, chat("m:5550123:1", f" \t{code}\t ")) == JOB_SESSION


@pytest.mark.parametrize(
    "text",
    [
        "{code}.",
        "{code}\n",
        "x{code}",
        "１１２６",
    ],
)
def test_text_that_is_not_exactly_the_code_is_not_the_code(
    setting: Setting, text: str
) -> None:
    setting.questions.append(OpenQuestion(CHANNEL, JOB_SESSION, ask(), JOB_SESSION))
    run(current_is(setting, "sess-current"))
    typed = text.format(code=approval_code(APPROVAL))
    assert routed_to(setting, chat("m:5550123:1", typed)) == "sess-current"


def test_a_code_reaches_only_a_question_that_needs_one_on_this_channel(
    setting: Setting,
) -> None:
    setting.questions.extend(
        [
            OpenQuestion(CHANNEL, JOB_SESSION, ask(needs_code=False), JOB_SESSION),
            OpenQuestion("terminal", "sess-terminal", ask(), "sess-terminal"),
        ]
    )
    run(current_is(setting, "sess-current"))
    code = approval_code(APPROVAL)
    assert routed_to(setting, chat("m:5550123:1", code)) == "sess-current"


def test_a_code_forwarded_or_given_as_a_command_is_not_the_code(
    setting: Setting,
) -> None:
    setting.questions.append(OpenQuestion(CHANNEL, JOB_SESSION, ask(), JOB_SESSION))
    run(current_is(setting, "sess-current"))
    code = approval_code(APPROVAL)
    forwarded = chat("m:5550123:1", code, outside=True)
    assert routed_to(setting, forwarded) == "sess-current"
    stopping = dataclasses.replace(command("m:5550123:2", "stop"), text=code)
    assert routed_to(setting, stopping) == "sess-current"


def test_two_open_questions_with_one_code_match_neither(setting: Setting) -> None:
    first, second = _two_ids_with_one_code()
    setting.questions.extend(
        [
            OpenQuestion(CHANNEL, JOB_SESSION, ask(first), JOB_SESSION),
            OpenQuestion(CHANNEL, "sess-job-two", ask(second), "sess-job-two"),
        ]
    )
    run(current_is(setting, "sess-current"))
    code = approval_code(first)
    assert routed_to(setting, chat("m:5550123:1", code)) == "sess-current"


def _two_ids_with_one_code() -> tuple[str, str]:
    seen: dict[str, str] = {}
    for place in range(100_000):
        approval_id = f"{place:016x}"
        code = approval_code(approval_id)
        if code in seen:
            return seen[code], approval_id
        seen[code] = approval_id
    raise AssertionError("no two ids share a code")


def test_a_code_follows_its_question_s_session_where_it_was_moved(
    setting: Setting,
) -> None:
    # One question asked on the phone and moved to the Mac since, and one
    # asked at the Mac and moved to the phone: the code typed on the phone
    # is the second's.
    first, second = _two_ids_with_one_code()
    setting.questions.extend(
        [
            OpenQuestion(CHANNEL, "sess-moved-away", ask(first), "sess-moved-away"),
            # A helper's question, shown where its parent's messages go.
            OpenQuestion("mac", "sess-helper", ask(second), "sess-moved-here"),
        ]
    )
    setting.moved.update({"sess-moved-away": "mac", "sess-moved-here": CHANNEL})
    run(current_is(setting, "sess-current"))
    typed = chat("m:5550123:1", approval_code(second))
    assert routed_to(setting, typed) == "sess-helper"


def test_the_terminal_and_the_mac_app_are_one_place_for_a_code(
    setting: Setting,
) -> None:
    setting.questions.append(
        OpenQuestion("terminal", "sess-terminal", ask(), "sess-terminal")
    )
    run(current_is(setting, "sess-current"))
    typed = dataclasses.replace(
        chat("m:5550123:1", approval_code(APPROVAL)), channel="mac"
    )
    assert routed_to(setting, typed) == "sess-terminal"


# A reply.


def test_a_reply_to_a_message_shown_goes_to_that_messages_session(
    setting: Setting,
) -> None:
    # Even a stop: the message it replies to names its run over the one working.
    setting.working[CHANNEL] = (JOB_SESSION,)
    run(a_reply_shown(setting, "sess-earlier", "m:5550123:70"))
    run(a_message_saved(setting, "sess-other", "m:5550123:70"))
    run(current_is(setting, "sess-current"))
    replying = chat("m:5550123:2", reply_to="m:5550123:70")
    assert routed_to(setting, replying) == "sess-earlier"
    stopping = command("m:5550123:3", "stop", reply_to="m:5550123:70")
    assert routed_to(setting, stopping) == "sess-earlier"


def test_a_reply_to_your_own_message_goes_to_its_session(setting: Setting) -> None:
    run(a_message_saved(setting, "sess-earlier", "m:5550123:60"))
    run(current_is(setting, "sess-current"))
    replying = chat("m:5550123:2", reply_to="m:5550123:60")
    assert routed_to(setting, replying) == "sess-earlier"


def test_a_reply_to_a_message_nobody_knows_goes_to_the_current_session(
    setting: Setting,
) -> None:
    run(current_is(setting, "sess-current"))
    replying = chat("m:5550123:2", reply_to="m:5550123:99")
    assert routed_to(setting, replying) == "sess-current"


def test_a_reply_to_a_notice_goes_to_the_current_session(setting: Setting) -> None:
    # The service's own session holds its notices, and no run starts there.
    run(a_reply_shown(setting, service_session_id(), "m:5550123:80"))
    run(current_is(setting, "sess-current"))
    replying = chat("m:5550123:2", reply_to="m:5550123:80")
    assert routed_to(setting, replying) == "sess-current"


# A stop.


def test_a_stop_nothing_else_places_goes_to_the_run_that_is_working(
    setting: Setting,
) -> None:
    setting.working[CHANNEL] = (JOB_SESSION,)
    run(current_is(setting, "sess-current"))
    assert routed_to(setting, command("m:5550123:3", "stop")) == JOB_SESSION
    replying = command("m:5550123:4", "stop", reply_to="m:5550123:99")
    assert routed_to(setting, replying) == JOB_SESSION


def test_a_stop_goes_to_the_chat_s_own_run_when_two_are_working(
    setting: Setting,
) -> None:
    # One run in each lane: a job's in the chat lane, the chat's own in the
    # coding lane.
    setting.working[CHANNEL] = (JOB_SESSION, "sess-current")
    run(current_is(setting, "sess-current"))
    assert routed_to(setting, command("m:5550123:3", "stop")) == "sess-current"
    setting.working[CHANNEL] = (JOB_SESSION, "sess-other")
    assert routed_to(setting, command("m:5550123:4", "stop")) == JOB_SESSION


def test_a_message_is_never_sent_to_the_working_run(setting: Setting) -> None:
    setting.working[CHANNEL] = (JOB_SESSION,)
    run(current_is(setting, "sess-current"))
    assert routed_to(setting, chat("m:5550123:3", "stop please")) == "sess-current"


def test_a_stop_with_no_run_working_goes_to_the_current_session(
    setting: Setting,
) -> None:
    setting.working["terminal"] = ("sess-terminal",)
    run(current_is(setting, "sess-current"))
    assert routed_to(setting, command("m:5550123:3", "stop")) == "sess-current"


# The current session, or a new one.


def test_a_message_with_no_other_place_starts_a_session_saved_as_current(
    setting: Setting,
) -> None:
    started = routed_to(setting, chat("m:5550123:1"))
    assert started == session_id_for(CHANNEL, "m:5550123:1")
    assert run(setting.conversations.current(CHANNEL, CHAT)) == started
    assert routed_to(setting, chat("m:5550123:2")) == started


def test_a_message_given_again_names_the_same_session(setting: Setting) -> None:
    first = routed_to(setting, chat("m:5550123:1"))
    assert routed_to(setting, chat("m:5550123:1")) == first


def test_each_chat_has_its_own_current_session(setting: Setting) -> None:
    mine = routed_to(setting, chat("m:5550123:1"))
    other = dataclasses.replace(chat("m:777:1"), conversation="chat:777")
    assert routed_to(setting, other) == session_id_for(CHANNEL, "m:777:1") != mine


# The commands before the inbox.


@dataclass
class Told:
    """The lines sent straight to the chat, and the acks, in one order."""

    events: list[str] = field(default_factory=lambda: [])

    async def tell(self, text: str) -> None:
        self.events.append(f"tell {text}")


class AckingChannel:
    """Just enough of a channel for the intake: it notes each ack."""

    def __init__(self, told: Told) -> None:
        self._told = told

    async def ack(self, native_id: str) -> None:
        self._told.events.append(f"ack {native_id}")


def intake_of(setting: Setting, told: Told, woken: list[int]) -> ChatIntake:
    async def status() -> str:
        return "Made-up status."

    async def workspaces() -> str:
        return "Made-up workspaces."

    log = InMemoryEventLog({}, 20_000)
    return ChatIntake(
        # The intake of a chat calls only ack on its channel.
        channel=AckingChannel(told),  # pyright: ignore[reportArgumentType]
        inbox=setting.inbox,
        log=log,
        routes=setting.deps(),
        running=RunningSessions(),
        wake=lambda: woken.append(1),
        tell=told.tell,
        status=status,
        workspaces=workspaces,
        roots=SessionRoots(log),
        default_branches={"shop": "main"},
        pairing=no_pairing,
        starts_here=starts_elsewhere,
    )


def take_all(setting: Setting, messages: Sequence[Inbound]) -> tuple[list[str], int]:
    told = Told()
    woken: list[int] = []
    intake = intake_of(setting, told, woken)

    async def scenario() -> None:
        for message in messages:
            assert await take_from_chat(message, intake) is None

    asyncio.run(scenario())
    return told.events, len(woken)


def test_a_message_is_kept_here_when_its_run_would_start_here(
    setting: Setting,
) -> None:
    run(current_is(setting, "sess-current"))
    asked: list[str | None] = []

    async def starts_here(model: str | None) -> bool:
        asked.append(model)
        return True

    intake = dataclasses.replace(
        intake_of(setting, Told(), []), starts_here=starts_here
    )
    assert run(take_from_chat(chat("m:5550123:5", "Hello."), intake)) is None
    assert [row.inbound.kept_here for row in run(setting.inbox.pending())] == [True]
    assert asked == [None]


def pending_sessions(setting: Setting) -> list[tuple[str, str]]:
    rows = run(setting.inbox.pending())
    return [(row.inbound.native_id, row.inbound.conversation) for row in rows]


def test_new_saves_a_new_current_session_then_confirms_then_says_so(
    setting: Setting,
) -> None:
    run(current_is(setting, "sess-current"))
    events, woken = take_all(setting, [command("m:5550123:5", "new")])
    assert events == ["ack m:5550123:5", f"tell {NEW_SESSION}"]
    fresh = session_id_for(CHANNEL, "m:5550123:5")
    assert run(setting.conversations.current(CHANNEL, CHAT)) == fresh
    assert pending_sessions(setting) == [] and woken == 0
    take_all(setting, [chat("m:5550123:6")])
    assert pending_sessions(setting) == [("m:5550123:6", fresh)]


def coding(native_id: str, text: str) -> Inbound:
    return chat(native_id, text, "command", command="code")


def test_code_starts_a_new_current_session_whose_first_message_asks_for_a_copy(
    setting: Setting,
) -> None:
    run(current_is(setting, "sess-current"))
    asked = coding("m:5550123:5", "/code shop Add a discount\nto the cart.")
    events, woken = take_all(setting, [asked])
    assert events == ["ack m:5550123:5"] and woken == 1
    fresh = session_id_for(CHANNEL, "m:5550123:5")
    assert run(setting.conversations.current(CHANNEL, CHAT)) == fresh
    (row,) = run(setting.inbox.pending())
    assert (row.inbound.conversation, row.inbound.kind) == (fresh, "message")
    assert (row.inbound.text, row.inbound.command) == (
        "Add a discount\nto the cart.",
        None,
    )
    assert row.inbound.workspace == WorkspaceAsk(
        session_workspace_id(fresh),
        WorkspaceRequest(
            repo="shop",
            base=None,
            head=None,
            mode="code",
            pull=None,
            kept_here=False,
            head_is_own=True,
            job=None,
        ),
    )
    # Given again, as after a kill: the same session, and the row kept once.
    take_all(setting, [asked])
    assert run(setting.conversations.current(CHANNEL, CHAT)) == fresh
    assert len(run(setting.inbox.pending())) == 1


def test_a_kept_code_asks_for_a_kept_copy(setting: Setting) -> None:
    asked = dataclasses.replace(
        coding("m:5550123:5", "/code shop Add a discount."), kept_here=True
    )
    take_all(setting, [asked])
    (row,) = run(setting.inbox.pending())
    assert row.inbound.kept_here
    assert row.inbound.workspace is not None
    assert row.inbound.workspace.request.kept_here


@pytest.mark.parametrize("text", ["/code", "/code shop", "/code  shop  "])
def test_code_with_no_repository_or_task_says_how_to_write_it(
    setting: Setting, text: str
) -> None:
    run(current_is(setting, "sess-current"))
    events, woken = take_all(setting, [coding("m:5550123:5", text)])
    assert events == ["ack m:5550123:5", f"tell {CODE_USAGE}"]
    assert pending_sessions(setting) == [] and woken == 0
    assert run(setting.conversations.current(CHANNEL, CHAT)) == "sess-current"


def reviewing(native_id: str, text: str) -> Inbound:
    return chat(native_id, text, "command", command="review")


def test_review_starts_a_new_current_session_whose_first_message_asks_for_it(
    setting: Setting,
) -> None:
    run(current_is(setting, "sess-current"))
    asked = reviewing("m:5550123:5", "/review@made_up_lamp_bot shop 42")
    events, woken = take_all(setting, [asked])
    assert events == ["ack m:5550123:5"] and woken == 1
    fresh = session_id_for(CHANNEL, "m:5550123:5")
    assert run(setting.conversations.current(CHANNEL, CHAT)) == fresh
    (row,) = run(setting.inbox.pending())
    assert (row.inbound.conversation, row.inbound.kind) == (fresh, "message")
    assert (row.inbound.text, row.inbound.command) == (
        "[Review pull request #42 of shop.]",
        None,
    )
    # No request yet: the pull request's commits are known once fetched.
    assert row.inbound.workspace == WorkspaceAsk(
        session_workspace_id(fresh), None, PullAsk("shop", 42, "main")
    )
    # Given again, as after a kill: the same session, and the row kept once.
    take_all(setting, [asked])
    assert run(setting.conversations.current(CHANNEL, CHAT)) == fresh
    assert len(run(setting.inbox.pending())) == 1


def test_a_kept_review_stays_kept(setting: Setting) -> None:
    asked = dataclasses.replace(
        reviewing("m:5550123:5", "/review shop 7"), kept_here=True
    )
    take_all(setting, [asked])
    (row,) = run(setting.inbox.pending())
    assert row.inbound.kept_here


@pytest.mark.parametrize(
    "text",
    [
        "/review",
        "/review shop",
        "/review shop 0",
        "/review shop 042",
        "/review shop -4",
        "/review shop forty",
        "/review shop \u0664\u0662",
        "/review shop 42 now",
    ],
)
def test_review_of_another_shape_says_how_to_write_it(
    setting: Setting, text: str
) -> None:
    run(current_is(setting, "sess-current"))
    events, woken = take_all(setting, [reviewing("m:5550123:5", text)])
    assert events == ["ack m:5550123:5", f"tell {REVIEW_USAGE}"]
    assert pending_sessions(setting) == [] and woken == 0
    assert run(setting.conversations.current(CHANNEL, CHAT)) == "sess-current"


def test_review_of_a_repository_not_in_your_settings_says_so(
    setting: Setting,
) -> None:
    run(current_is(setting, "sess-current"))
    events, woken = take_all(setting, [reviewing("m:5550123:5", "/review cafe 42")])
    assert events == ["ack m:5550123:5", f"tell {NO_REPOSITORY.format(repo='cafe')}"]
    assert pending_sessions(setting) == [] and woken == 0
    assert run(setting.conversations.current(CHANNEL, CHAT)) == "sess-current"


def test_status_answers_then_confirms_and_saves_nothing(setting: Setting) -> None:
    events, woken = take_all(setting, [command("m:5550123:5", "status")])
    assert events == ["tell Made-up status.", "ack m:5550123:5"]
    assert pending_sessions(setting) == [] and woken == 0
    assert run(setting.conversations.current(CHANNEL, CHAT)) is None


def test_a_stop_is_routed_then_saved_and_raises_the_flag(setting: Setting) -> None:
    setting.working[CHANNEL] = (JOB_SESSION,)
    told = Told()
    intake = intake_of(setting, told, [])

    async def scenario() -> bool:
        assert await take_from_chat(command("m:5550123:5", "stop"), intake) is None
        return intake.running.stop_asked(JOB_SESSION)

    assert asyncio.run(scenario())
    assert pending_sessions(setting) == [("m:5550123:5", JOB_SESSION)]


def test_a_press_of_a_question_not_open_is_confirmed_then_answered(
    setting: Setting,
) -> None:
    events, woken = take_all(setting, [press("c:p1")])
    assert events == ["ack c:p1", f"tell {NOT_OPEN}"]
    assert pending_sessions(setting) == [] and woken == 0


def test_a_press_of_a_question_shown_is_saved_in_its_session(setting: Setting) -> None:
    run(a_question_shown(setting))
    events, woken = take_all(setting, [press("c:p1")])
    assert events == ["ack c:p1"] and woken == 1
    assert pending_sessions(setting) == [("c:p1", QUESTION_SESSION)]


def test_a_command_or_press_from_a_stranger_is_dropped_before_anything(
    setting: Setting,
) -> None:
    stranger = Sender(id="777", verified=False)
    messages = [
        dataclasses.replace(command("m:777:1", "new"), sender=stranger),
        dataclasses.replace(command("m:777:2", "status"), sender=stranger),
        dataclasses.replace(press("c:p2"), sender=stranger),
        dataclasses.replace(chat("m:777:3"), sender=stranger),
    ]
    events, woken = take_all(setting, messages)
    assert events == ["ack m:777:1", "ack m:777:2", "ack c:p2", "ack m:777:3"]
    assert pending_sessions(setting) == [] and woken == 0
    assert run(setting.conversations.current(CHANNEL, CHAT)) is None


def test_a_message_is_routed_and_saved_before_it_is_confirmed(
    setting: Setting,
) -> None:
    events, woken = take_all(setting, [chat("m:5550123:1")])
    assert events == ["ack m:5550123:1"] and woken == 1
    started = session_id_for(CHANNEL, "m:5550123:1")
    assert pending_sessions(setting) == [("m:5550123:1", started)]


# The intake in safe mode.

SAFE = "Made-up safe mode notice."


class GivingChannel(AckingChannel):
    """A channel that gives these messages, then ends."""

    def __init__(self, told: Told, messages: Sequence[Inbound]) -> None:
        super().__init__(told)
        self._messages = messages

    async def receive(self) -> AsyncGenerator[Inbound]:
        for message in self._messages:
            yield message


def test_in_safe_mode_each_message_is_saved_then_told_why_nothing_answers(
    setting: Setting,
) -> None:
    told = Told()
    stranger = dataclasses.replace(
        chat("m:5550999:1"), sender=Sender(id="5550999", verified=False)
    )
    messages = [chat("m:5550123:5"), command("m:5550123:6", "status"), stranger]
    intake = dataclasses.replace(
        intake_of(setting, told, []),
        channel=GivingChannel(told, messages),  # pyright: ignore[reportArgumentType]
    )
    assert run(run_safe_intake(intake, SAFE)) is None
    assert told.events == [
        "ack m:5550123:5",
        f"tell {SAFE}",
        "tell Made-up status.",
        "ack m:5550123:6",
        # A stranger is told nothing.
        "ack m:5550999:1",
    ]
    assert [native_id for native_id, _ in pending_sessions(setting)] == ["m:5550123:5"]


# A pairing open.


def test_a_message_the_pairing_takes_is_confirmed_and_goes_no_further(
    setting: Setting,
) -> None:
    run(current_is(setting, "sess-current"))
    shown: list[str] = []

    async def pairing(inbound: Inbound) -> bool:
        shown.append(inbound.native_id)
        return inbound.text == "482913"

    told = Told()
    woken: list[int] = []
    intake = dataclasses.replace(intake_of(setting, told, woken), pairing=pairing)
    code = dataclasses.replace(chat("m:5550123:8"), text="482913")
    other = chat("m:5550123:9")

    async def scenario() -> None:
        assert await take_from_chat(code, intake) is None
        assert await take_from_chat(other, intake) is None

    asyncio.run(scenario())
    assert shown == ["m:5550123:8", "m:5550123:9"]
    assert told.events == ["ack m:5550123:8", "ack m:5550123:9"]
    # Only the message that is not the code is saved.
    assert [native for native, _ in pending_sessions(setting)] == ["m:5550123:9"]


def test_a_pairing_that_cannot_save_is_the_intakes_failure_and_confirms_nothing(
    setting: Setting,
) -> None:
    broken = Failure("unavailable", "unknown", "made up: the drive", "test")

    async def pairing(inbound: Inbound) -> Failure:
        del inbound
        return broken

    told = Told()
    intake = dataclasses.replace(intake_of(setting, told, []), pairing=pairing)
    code = dataclasses.replace(chat("m:5550123:8"), text="482913")
    assert asyncio.run(take_from_chat(code, intake)) is broken
    # Not confirmed, so Telegram gives the code again after a restart.
    assert told.events == []
    assert pending_sessions(setting) == []
