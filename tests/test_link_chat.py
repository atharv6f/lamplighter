"""`lamplighter chat` through the running service, over the owner link.

The whole service runs in the test's loop, wired as `main` wires it. The
keyboard is a pipe and the screen is held in memory, as a chat in its
own process reads and prints them.
"""

import asyncio
import dataclasses
import io
import os
import signal
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from lamplighter.adapters import CountingIds, TerminalChannel
from lamplighter.adapters.owner_socket_server import SOCKET_FILE, OwnerSocketServer
from lamplighter.adapters.terminal import REPEAT_LINE
from lamplighter.app.link_chat import (
    ENDED,
    KEPT,
    LEAVE_CODE,
    NO_SUCH_SESSION,
    NOT_A_ROOT,
    NOT_PRIVATE,
    NOT_REACHED,
    ON_TELEGRAM,
    PRIVATE_LINE,
    ChatTalk,
    chat_over_link,
)
from lamplighter.app.service import run_service
from lamplighter.core import MAC_CHANNEL
from lamplighter.core.link import marked
from lamplighter.ports import JsonObject, owner_records, owner_wire, session_id_for
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, Watch, connection_ended, refusal
from lamplighter.ports.owner_records import LinkHelloParams, LinkHelloReturns
from tests.fake_clock import FakeClock
from tests.footer_kit import passed
from tests.owner_link.fake import FakeService
from tests.owner_link.samples import sample_record
from tests.service_kit import (
    Served,
    ended,
    served,
    stop_politely,
    until,
    wired_to_watch,
)
from tests.terminal_kit import Keyboard, Screen
from tests.test_owner_socket import HeldStream

WAIT_S = 10.0


@dataclass
class At:
    """You at a terminal: what you type, what you see, and what is said wrong."""

    keyboard: Keyboard
    screen: Screen
    errors: io.StringIO

    def chat(
        self, path: Path, session_id: str | None, private: bool = False
    ) -> Coroutine[object, object, int | None]:
        terminal = TerminalChannel(
            session_id or "",
            FakeClock(),
            CountingIds(),
            self.keyboard.reader,
            self.screen,
        )
        ids = CountingIds("chat")
        talk = ChatTalk(lambda: terminal, self.screen, self.errors, ids.new_id)
        return chat_over_link(path, session_id, private, talk)

    def shows(self, text: str) -> Callable[[], bool]:
        return lambda: text in self.screen.getvalue()


def at_terminal() -> At:
    return At(Keyboard(), Screen(), io.StringIO())


def with_service[T](made: Served, scene: Callable[[Path], Awaitable[T]]) -> T:
    """Run the service, play `scene` at its socket, then stop it politely."""

    async def whole() -> T:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        path = made.folder / SOCKET_FILE
        await until(path.exists, "open its socket")
        try:
            return await scene(path)
        finally:
            stop_politely()
            assert await ended(running) == 0

    return asyncio.run(whole())


def test_a_new_session_starts_with_your_first_line_and_its_reply_is_shown(
    short_tmp: Path,
) -> None:
    made = wired_to_watch(served(short_tmp, paired=False))
    you = at_terminal()

    async def scene(path: Path) -> int | None:
        chatting = asyncio.ensure_future(you.chat(path, None))
        await until(you.shows("> "), "show the prompt")
        you.keyboard.type(b"Hello.\n")
        await until(you.shows(f"{passed('Answer 1.')}\n> "), "answer")
        you.keyboard.close()
        return await asyncio.wait_for(chatting, WAIT_S)

    try:
        assert with_service(made, scene) == 0
    finally:
        you.keyboard.done()
    lines = you.screen.getvalue()
    session = lines.splitlines()[0].removeprefix("> Session ")
    assert lines == (f"> Session {session}\n[model call 1]\n{passed('Answer 1.')}\n> ")
    assert you.errors.getvalue() == ""
    assert len(made.model.requests) == 1


# A made-up service behind the real socket, in the test's own loop: it
# answers each read and act as the test sets, and the test puts what its
# watch brings.

SESSION = "s-made-up"
RUN = "r-made-up"
QUESTION = "q-made-up"


def session(**changed: object) -> records.Session:
    """A plain chat on the Mac, waiting for you."""
    made: records.Session = sample_record(
        records.Session,
        id=SESSION,
        session_kind="chat",
        began_on="mac",
        reply_place="mac",
        private=False,
        parent=None,
        state="idle",
        run=RUN,
        question=None,
    )
    return dataclasses.replace(made, **changed)  # pyright: ignore[reportArgumentType]


def question(**changed: object) -> records.Question:
    """An open question of the session that a press answers."""
    made: records.Question = sample_record(
        records.Question,
        id=QUESTION,
        session=SESSION,
        run=RUN,
        at="2026-12-01T10:00:00.000000Z",
        expires_at="2026-12-01T10:30:00.000000Z",
        level="press",
        summary=marked("launch asks for your yes: a change.", "harness"),
        shown="ab" * 32,
        code=None,
        parent=None,
        ending=None,
    )
    return dataclasses.replace(made, **changed)  # pyright: ignore[reportArgumentType]


def reply(item_id: str, text: str, **changed: object) -> records.ReplyItem:
    made = records.ReplyItem(
        id=item_id,
        run=RUN,
        at="2026-12-01T10:00:00.000000Z",
        reply_kind="reply",
        text=marked(text, "model"),
        held=False,
        out_id=f"out-{item_id}",
        maybe_repeat=False,
    )
    return dataclasses.replace(made, **changed)  # pyright: ignore[reportArgumentType]


def message(item_id: str, text: str) -> records.MessageItem:
    return records.MessageItem(
        id=item_id,
        at="2026-12-01T10:00:00.000000Z",
        text=marked(text, "you"),
        sent_from="mac",
        run=RUN,
        kept=False,
        taken_back=False,
    )


def step(
    item_id: str, number: int, ended: bool, state: records.StepState | None = None
) -> records.StepItem:
    made: records.StepItem = sample_record(
        records.StepItem,
        id=item_id,
        run=RUN,
        step=number,
        tool="launch",
        ended_at="2026-12-01T10:00:01.000000Z" if ended else None,
        state=state or ("done" if ended else "running"),
    )
    return made


def run(state: records.RunState) -> records.Run:
    made: records.Run = sample_record(
        records.Run, id=RUN, session=SESSION, state=state, totals=None
    )
    return made


def changes(*changed: records.Change) -> records.WatchChangesParams:
    return records.WatchChangesParams(
        pos=1, at="2026-12-01T10:00:00.000000Z", changes=changed
    )


def items(*made: records.Item) -> tuple[records.ItemChange, ...]:
    return tuple(records.ItemChange(session=SESSION, item=item) for item in made)


def result(record: object) -> JsonObject:
    return owner_wire.to_wire(record)


@dataclass
class ScriptedLink:
    """A link that answers as the test sets. Satisfies OwnerLink.

    `acts` holds each act's call and params, in order. An act with no
    answer set gets a made-up record of its result.
    """

    found: records.Session | Refusal | None = None
    timeline: tuple[records.Item, ...] = ()
    open_questions: tuple[records.Question, ...] = ()
    answers: dict[str, JsonObject | Refusal] = field(
        default_factory=dict[str, JsonObject | Refusal]
    )
    hello_refused: Refusal | None = None
    watch_refused: Refusal | None = None
    acts: list[tuple[str, JsonObject]] = field(
        default_factory=list[tuple[str, JsonObject]]
    )
    stream: HeldStream = field(default_factory=HeldStream)
    # Each act waits for this, when set, as a service that is cut off would.
    held: asyncio.Event | None = None

    async def hello(self, params: LinkHelloParams) -> LinkHelloReturns | Refusal:
        return self.hello_refused or FakeService().hello()

    async def read(self, call: str, params: JsonObject) -> JsonObject | Refusal:
        if call == "session.get":
            found = self.found
            assert found is not None, "no session was set"
            if isinstance(found, Refusal):
                return found
            return result(records.SessionGetReturns(session=found, at_pos=1))
        assert call == "session.timeline", call
        return result(
            records.SessionTimelineReturns(items=self.timeline, runs=(), at_pos=1)
        )

    async def act(self, call: str, params: JsonObject) -> JsonObject | Refusal:
        self.acts.append((call, params))
        if self.held is not None:
            await self.held.wait()
        answer = self.answers.get(call)
        if answer is not None:
            return answer
        returns = owner_records.CALLS[call].returns
        return result(
            sample_record(returns, kept=False)
            if call in _KEPT
            else sample_record(returns)
        )

    async def watch(self, after_pos: int | None) -> Watch | Refusal:
        if self.watch_refused is not None:
            return self.watch_refused
        snapshot: records.WatchOpenReturns = sample_record(
            records.WatchOpenReturns, questions=self.open_questions, start_over=False
        )
        return Watch(snapshot=snapshot, stream=self.stream)

    def calls(self) -> list[str]:
        """Each act's call, with no receipt."""
        return [call for call, _ in self.acts if call != "delivery.shown"]


_KEPT = ("session.send", "session.start")


def with_link(
    folder: Path, link: ScriptedLink, scene: Callable[[Path], Awaitable[None]]
) -> None:
    """Serve `link` at a socket in `folder` while `scene` plays."""

    async def whole() -> None:
        path = folder / SOCKET_FILE
        socket = OwnerSocketServer(path, FakeClock(), os.getuid(), lambda: link)
        assert await socket.open() is None
        try:
            await asyncio.wait_for(scene(path), WAIT_S)
        finally:
            await socket.close()

    asyncio.run(whole())


def chatting(
    folder: Path,
    link: ScriptedLink,
    you: At,
    play: Callable[[], Awaitable[None]],
    session_id: str | None = SESSION,
    private: bool = False,
) -> int | None:
    """Chat on the session while `play` plays, and give the chat's exit code."""
    code: list[int | None] = []

    async def scene(path: Path) -> None:
        chat = asyncio.ensure_future(you.chat(path, session_id, private))
        try:
            await play()
        finally:
            you.keyboard.close()
        code.append(await chat)

    try:
        with_link(folder, link, scene)
    finally:
        you.keyboard.done()
    return code[0]


def params_of(link: ScriptedLink, call: str) -> list[JsonObject]:
    return [params for made, params in link.acts if made == call]


def test_a_yes_typed_to_a_question_answers_it_by_its_id(short_tmp: Path) -> None:
    link, you = ScriptedLink(found=session()), at_terminal()

    async def play() -> None:
        await until(you.shows("> "), "show the prompt")
        asked = session(state="asking", question=QUESTION)
        link.stream.messages.put_nowait(
            changes(records.SessionChange(session=asked), *items(question()))
        )
        await until(you.shows("[launch asks for your yes: a change.]"), "ask")
        await until(you.shows("UTC.]\n> "), "show the prompt again")
        you.keyboard.type(b"Yes\n")
        await until(lambda: link.calls() == ["question.answer"], "answer")

    assert chatting(short_tmp, link, you, play) == 0
    (answered,) = params_of(link, "question.answer")
    assert answered["question"] == QUESTION
    assert answered["answer"] == "yes"
    assert answered["shown"] == "ab" * 32
    assert answered["proof"] is None


def test_a_strong_yes_takes_the_code_and_a_bare_yes_runs_nothing(
    short_tmp: Path,
) -> None:
    strong = question(level="strong", code="0427")
    link, you = ScriptedLink(found=session()), at_terminal()

    async def play() -> None:
        await until(you.shows("> "), "show the prompt")
        link.stream.messages.put_nowait(changes(*items(strong)))
        await until(you.shows("Type 0427 to run it once.]"), "show the code")
        you.keyboard.type(b"yes\n")
        await until(you.shows("]\n[This one needs the code."), "say so again")
        you.keyboard.type(b"0427\n")
        await until(lambda: link.calls() == ["question.answer"], "answer")

    assert chatting(short_tmp, link, you, play) == 0
    (answered,) = params_of(link, "question.answer")
    assert answered["answer"] == "yes"
    assert answered["proof"] == {"kind": "code", "code": "0427"}


def test_a_no_to_a_strong_question_needs_no_code(short_tmp: Path) -> None:
    strong = question(level="strong", code="0427")
    link, you = ScriptedLink(found=session()), at_terminal()

    async def play() -> None:
        link.stream.messages.put_nowait(changes(*items(strong)))
        await until(you.shows("Type 0427"), "show the code")
        you.keyboard.type(b"no\n")
        await until(lambda: link.calls() == ["question.answer"], "answer")

    assert chatting(short_tmp, link, you, play) == 0
    (answered,) = params_of(link, "question.answer")
    assert (answered["answer"], answered["proof"]) == ("no", None)


def test_any_other_line_while_a_question_is_open_is_a_message(
    short_tmp: Path,
) -> None:
    link, you = ScriptedLink(found=session()), at_terminal()

    async def play() -> None:
        link.stream.messages.put_nowait(changes(*items(question())))
        await until(you.shows("asks for your yes"), "ask")
        you.keyboard.type(b"Leave it.\n")
        await until(lambda: link.calls() == ["session.send"], "send")

    assert chatting(short_tmp, link, you, play) == 0
    (sent,) = params_of(link, "session.send")
    assert (sent["session"], sent["text"]) == (SESSION, "Leave it.")


def test_a_closed_question_takes_no_answer(short_tmp: Path) -> None:
    ended = question(ending="run_ended")
    link, you = ScriptedLink(found=session()), at_terminal()

    async def play() -> None:
        link.stream.messages.put_nowait(changes(*items(question())))
        await until(you.shows("asks for your yes"), "ask")
        link.stream.messages.put_nowait(changes(*items(ended)))
        await asyncio.sleep(0.05)
        you.keyboard.type(b"yes\n")
        await until(lambda: link.calls() == ["session.send"], "send")

    assert chatting(short_tmp, link, you, play) == 0


def test_a_new_session_is_started_with_the_id_its_request_names(
    short_tmp: Path,
) -> None:
    link, you = ScriptedLink(), at_terminal()

    async def play() -> None:
        await until(you.shows("> "), "show the prompt")
        you.keyboard.type(b"Hello.\n")
        await until(you.shows("Session "), "start")
        you.keyboard.type(b"Again.\n")
        await until(lambda: len(link.calls()) == 2, "send")

    assert chatting(short_tmp, link, you, play, session_id=None, private=True) == 0
    started = session_id_for(MAC_CHANNEL, "chat-0001")
    assert link.calls() == ["session.start", "session.send"]
    (start,) = params_of(link, "session.start")
    assert (start["text"], start["private"]) == ("Hello.", True)
    (sent,) = params_of(link, "session.send")
    assert sent["session"] == started
    assert you.screen.getvalue().startswith(f"{PRIVATE_LINE}\n> Session {started}\n")


@pytest.mark.parametrize(
    ("effect", "next_call", "started"),
    [("none", "session.start", False), ("done", "session.send", True)],
)
def test_a_start_refused_with_nothing_saved_leaves_the_next_line_to_start_it(
    short_tmp: Path, effect: str, next_call: str, started: bool
) -> None:
    # A start saved with its refusal, as at a cap, made the session.
    refused = dataclasses.replace(refusal("not_ready", "Not now."), effect=effect)
    link = ScriptedLink(answers={"session.start": refused})
    you = at_terminal()

    async def play() -> None:
        await until(you.shows("> "), "show the prompt")
        you.keyboard.type(b"Hello.\n")
        await until(you.shows("[Not now.]"), "refusal")
        you.keyboard.type(b"Again.\n")
        await until(lambda: len(link.calls()) == 2, "second line")

    assert chatting(short_tmp, link, you, play, session_id=None) == 0
    assert link.calls() == ["session.start", next_call]
    assert ("Session " in you.screen.getvalue()) == started


def test_a_new_session_gets_no_prompt_before_the_watch_says_it_waits(
    short_tmp: Path,
) -> None:
    link, you = ScriptedLink(), at_terminal()
    started = session_id_for(MAC_CHANNEL, "chat-0001")
    working = dataclasses.replace(run("working"), session=started)
    waiting = records.SessionChange(session=session(id=started))

    async def play() -> None:
        you.keyboard.type(b"Hello.\n")
        await until(you.shows("Session "), "start")
        link.stream.messages.put_nowait(changes(records.RunChange(run=working)))
        answer = records.ItemChange(session=started, item=reply("i-1", "Done."))
        link.stream.messages.put_nowait(changes(answer))
        link.stream.messages.put_nowait(changes(waiting))
        await until(you.shows("Done.\n> "), "show the prompt after the reply")

    assert chatting(short_tmp, link, you, play, session_id=None) == 0
    assert you.screen.getvalue() == f"> Session {started}\n[model call 1]\nDone.\n> "


def test_a_reply_is_shown_once_with_its_receipt_and_then_the_prompt(
    short_tmp: Path,
) -> None:
    link, you = ScriptedLink(found=session(state="working")), at_terminal()
    answer = reply("i-1", "Done.")

    async def play() -> None:
        link.stream.messages.put_nowait(changes(*items(answer)))
        link.stream.messages.put_nowait(
            changes(*items(answer), records.SessionChange(session=session()))
        )
        await until(you.shows("Done.\n> "), "reply")
        await until(lambda: params_of(link, "delivery.shown") != [], "receipt")

    assert chatting(short_tmp, link, you, play) == 0
    assert you.screen.getvalue() == "Done.\n> "
    (receipt,) = params_of(link, "delivery.shown")
    assert receipt["out_id"] == "out-i-1"


def test_a_notice_is_bracketed_and_a_repeat_is_marked(short_tmp: Path) -> None:
    link, you = ScriptedLink(found=session()), at_terminal()
    notice = reply("i-2", "The run stopped.", reply_kind="notice", maybe_repeat=True)

    async def play() -> None:
        link.stream.messages.put_nowait(changes(*items(notice)))
        await until(you.shows("[The run stopped.]"), "notice")

    assert chatting(short_tmp, link, you, play) == 0
    assert f"{REPEAT_LINE}\n[The run stopped.]" in you.screen.getvalue()


def test_what_the_newest_run_said_is_shown_as_you_attach(short_tmp: Path) -> None:
    timeline = (
        message("i-1", "First."),
        reply("i-2", "Old answer."),
        message("i-3", "Second."),
        reply("i-4", "New answer."),
    )
    link = ScriptedLink(
        found=session(state="asking"), timeline=timeline, open_questions=(question(),)
    )
    you = at_terminal()

    async def play() -> None:
        await until(you.shows("> "), "show the prompt")

    assert chatting(short_tmp, link, you, play) == 0
    shown = you.screen.getvalue()
    assert "Old answer." not in shown
    assert shown.startswith(f"New answer.\n{REPEAT_LINE}\n[launch asks for your yes")
    assert [p["out_id"] for p in params_of(link, "delivery.shown")] == ["out-i-4"]


def test_a_helpers_question_is_asked_in_its_parents_chat(short_tmp: Path) -> None:
    link, you = ScriptedLink(found=session()), at_terminal()
    helper = session(id="s-helper", parent=SESSION, session_kind="helper")
    asked = question(session="s-helper", parent=SESSION, id="q-helper")

    async def play() -> None:
        link.stream.messages.put_nowait(
            changes(
                records.SessionChange(session=helper),
                records.ItemChange(session="s-helper", item=asked),
                records.ItemChange(session="s-helper", item=reply("i-9", "Inside.")),
                records.ItemChange(session="s-helper", item=step("i-8", 1, False)),
            )
        )
        await until(you.shows("asks for your yes"), "ask")
        you.keyboard.type(b"no\n")
        await until(lambda: link.calls() == ["question.answer"], "answer")

    assert chatting(short_tmp, link, you, play) == 0
    assert params_of(link, "question.answer")[0]["question"] == "q-helper"
    # What a helper says and does is for its parent's run, not for you.
    assert "Inside." not in you.screen.getvalue()
    assert "[tool" not in you.screen.getvalue()


def test_another_sessions_changes_are_not_shown(short_tmp: Path) -> None:
    link, you = ScriptedLink(found=session()), at_terminal()
    elsewhere = records.ItemChange(session="s-other", item=reply("i-5", "Not yours."))
    other_run = dataclasses.replace(run("working"), id="r-other", session="s-other")

    async def play() -> None:
        link.stream.messages.put_nowait(
            changes(
                elsewhere,
                records.RunChange(run=other_run),
                *items(reply("i-6", "Yours.")),
            )
        )
        await until(you.shows("Yours."), "reply")

    assert chatting(short_tmp, link, you, play) == 0
    assert "Not yours." not in you.screen.getvalue()
    assert "[model call" not in you.screen.getvalue()


def test_a_run_first_seen_past_its_first_model_call_gets_no_line_for_it(
    short_tmp: Path,
) -> None:
    link, you = ScriptedLink(found=session(state="working")), at_terminal()
    later = dataclasses.replace(run("working"), totals=sample_record(records.RunTotals))

    async def play() -> None:
        link.stream.messages.put_nowait(changes(records.RunChange(run=later)))
        link.stream.messages.put_nowait(changes(*items(reply("i-1", "Done."))))
        await until(you.shows("Done."), "reply")

    assert chatting(short_tmp, link, you, play) == 0
    assert you.screen.getvalue() == "Done.\n"


def test_each_tool_call_and_each_model_call_has_its_line(short_tmp: Path) -> None:
    link, you = ScriptedLink(found=session(state="working")), at_terminal()

    async def play() -> None:
        link.stream.messages.put_nowait(changes(records.RunChange(run=run("working"))))
        link.stream.messages.put_nowait(
            changes(*items(step("i-1", 1, False), step("i-2", 1, False)))
        )
        link.stream.messages.put_nowait(changes(*items(step("i-1", 1, True))))
        link.stream.messages.put_nowait(changes(*items(step("i-2", 1, True))))
        await until(you.shows("[model call 2]"), "show the second call")

    assert chatting(short_tmp, link, you, play) == 0
    assert you.screen.getvalue() == (
        "[model call 1]\n[tool launch]\n[tool launch]\n[model call 2]\n"
    )


def test_a_tool_call_that_failed_is_said_once(short_tmp: Path) -> None:
    link, you = ScriptedLink(found=session(state="working")), at_terminal()

    async def play() -> None:
        link.stream.messages.put_nowait(changes(records.RunChange(run=run("working"))))
        link.stream.messages.put_nowait(changes(*items(step("i-1", 1, False))))
        failed = step("i-1", 1, True, "failed")
        link.stream.messages.put_nowait(changes(*items(failed)))
        # The same item again, as a later change to it brings it.
        link.stream.messages.put_nowait(changes(*items(failed)))
        link.stream.messages.put_nowait(changes(*items(reply("i-2", "Done."))))
        await until(you.shows("Done."), "show the reply")

    assert chatting(short_tmp, link, you, play) == 0
    assert you.screen.getvalue() == (
        "[model call 1]\n[tool launch]\n[tool launch failed]\n[model call 2]\nDone.\n"
    )


def test_a_run_that_ended_gets_no_line_for_a_model_call_it_will_not_make(
    short_tmp: Path,
) -> None:
    link, you = ScriptedLink(found=session(state="working")), at_terminal()

    async def play() -> None:
        link.stream.messages.put_nowait(changes(records.RunChange(run=run("working"))))
        link.stream.messages.put_nowait(changes(*items(step("i-1", 1, False))))
        link.stream.messages.put_nowait(changes(records.RunChange(run=run("ended"))))
        link.stream.messages.put_nowait(changes(*items(step("i-1", 1, True))))
        link.stream.messages.put_nowait(changes(*items(reply("i-2", "Stopped."))))
        await until(you.shows("Stopped."), "show the reply")

    assert chatting(short_tmp, link, you, play) == 0
    assert you.screen.getvalue() == "[model call 1]\n[tool launch]\nStopped.\n"


def test_a_yes_given_in_the_app_is_said_and_its_step_is_shown_only_after(
    short_tmp: Path,
) -> None:
    strong = question(level="strong")
    link, you = ScriptedLink(found=session(state="working")), at_terminal()

    async def play() -> None:
        link.stream.messages.put_nowait(
            changes(*items(strong, step("i-1", 1, False, "asking")))
        )
        await until(you.shows("only the Mac app can give"), "ask")
        link.stream.messages.put_nowait(
            changes(
                *items(question(level="strong", ending="yes"), step("i-1", 1, False))
            )
        )
        link.stream.messages.put_nowait(changes(*items(step("i-1", 1, True))))
        await until(you.shows("[tool launch]"), "show the step")

    assert chatting(short_tmp, link, you, play) == 0
    screen = you.screen.getvalue()
    assert screen.index("only the Mac app") < screen.index("[Answered yes.]")
    assert screen.index("[Answered yes.]") < screen.index("[tool launch]")
    assert screen.count("[tool launch]") == 1


def test_a_question_nobody_answered_says_so_and_its_step_never_ran(
    short_tmp: Path,
) -> None:
    link, you = ScriptedLink(found=session(state="working")), at_terminal()

    async def play() -> None:
        link.stream.messages.put_nowait(
            changes(*items(question(), step("i-1", 1, False, "asking")))
        )
        await until(you.shows("asks for your yes"), "ask")
        closed = question(ending="expired")
        refused = step("i-1", 1, True, "refused")
        link.stream.messages.put_nowait(changes(*items(closed, refused)))
        link.stream.messages.put_nowait(changes(*items(closed)))
        link.stream.messages.put_nowait(changes(*items(reply("i-2", "Left it."))))
        await until(you.shows("Left it."), "reply")

    assert chatting(short_tmp, link, you, play) == 0
    screen = you.screen.getvalue()
    assert screen.count("[No answer in time. It did not run.]") == 1
    assert "[tool launch]" not in screen


def test_a_question_this_chat_never_showed_is_not_said_to_end(
    short_tmp: Path,
) -> None:
    link, you = ScriptedLink(found=session(state="working")), at_terminal()

    async def play() -> None:
        link.stream.messages.put_nowait(changes(*items(question(ending="yes"))))
        link.stream.messages.put_nowait(changes(*items(reply("i-2", "Done."))))
        await until(you.shows("Done."), "reply")

    assert chatting(short_tmp, link, you, play) == 0
    assert you.screen.getvalue() == "Done.\n"


def test_a_question_brought_twice_is_shown_once(short_tmp: Path) -> None:
    link, you = ScriptedLink(found=session(state="working")), at_terminal()

    async def play() -> None:
        link.stream.messages.put_nowait(changes(*items(question())))
        link.stream.messages.put_nowait(changes(*items(question())))
        link.stream.messages.put_nowait(changes(*items(reply("i-2", "After."))))
        await until(you.shows("After."), "show the reply")

    assert chatting(short_tmp, link, you, play) == 0
    assert you.screen.getvalue().count("asks for your yes") == 1


def test_the_prompt_comes_back_once_the_session_waits_again(short_tmp: Path) -> None:
    link, you = ScriptedLink(found=session()), at_terminal()

    async def play() -> None:
        await until(you.shows("> "), "show the prompt")
        you.keyboard.type(b"Hello.\n")
        await until(lambda: link.calls() == ["session.send"], "send")
        working = records.SessionChange(session=session(state="working"))
        link.stream.messages.put_nowait(changes(working))
        # A run stopped before it brought anything still gives the prompt.
        link.stream.messages.put_nowait(
            changes(records.SessionChange(session=session()))
        )
        await until(you.shows("> > "), "show the prompt again")

    assert chatting(short_tmp, link, you, play) == 0


def test_a_private_session_says_so_without_being_asked(short_tmp: Path) -> None:
    link, you = ScriptedLink(found=session(private=True)), at_terminal()

    async def play() -> None:
        await until(you.shows("> "), "show the prompt")
        you.keyboard.type(b"Hello.\n")
        await until(lambda: link.calls() == ["session.send"], "send")

    assert chatting(short_tmp, link, you, play) == 0
    assert you.screen.getvalue().startswith(f"{PRIVATE_LINE}\n> ")


def test_a_helpers_question_open_as_you_attach_is_shown(short_tmp: Path) -> None:
    asked = question(session="s-helper", parent=SESSION, id="q-helper")
    link = ScriptedLink(found=session(state="asking"), open_questions=(asked,))
    you = at_terminal()

    async def play() -> None:
        await until(you.shows("asks for your yes"), "ask")

    assert chatting(short_tmp, link, you, play) == 0


def test_a_stop_names_the_run_you_saw_working(short_tmp: Path) -> None:
    link, you = ScriptedLink(found=session(state="working")), at_terminal()

    async def play() -> None:
        you.keyboard.type(b"stop\n")
        await until(lambda: link.calls() == ["session.stop"], "stop")

    assert chatting(short_tmp, link, you, play) == 0
    (stopped,) = params_of(link, "session.stop")
    assert (stopped["session"], stopped["run"]) == (SESSION, RUN)


def test_a_stop_with_no_run_open_sends_nothing(short_tmp: Path) -> None:
    link, you = ScriptedLink(found=session()), at_terminal()

    async def play() -> None:
        you.keyboard.type(b"stop\nHello.\n")
        await until(lambda: link.calls() != [], "send")

    assert chatting(short_tmp, link, you, play) == 0
    assert link.calls() == ["session.send"]


def test_a_message_safe_mode_keeps_is_said_to_be_kept(short_tmp: Path) -> None:
    kept = records.SessionSendReturns(message="i-1", kept=True, at_pos=1)
    link = ScriptedLink(found=session(), answers={"session.send": result(kept)})
    you = at_terminal()

    async def play() -> None:
        # Safe mode kept a message before, so the session waits for you.
        link.stream.messages.put_nowait(
            changes(records.SessionChange(session=session(state="kept")))
        )
        await asyncio.sleep(0.05)
        you.keyboard.type(b"Hello.\n")
        await until(you.shows(f"{KEPT}\n> "), "say it is kept")

    assert chatting(short_tmp, link, you, play) == 0


def test_a_refused_line_shows_the_services_words(short_tmp: Path) -> None:
    capped = refusal("cap_reached", "Today's cap is reached.")
    link = ScriptedLink(found=session(), answers={"session.send": capped})
    you = at_terminal()

    async def play() -> None:
        await until(you.shows("> "), "show the prompt")
        you.keyboard.type(b"Hello.\n")
        await until(you.shows("[Today's cap is reached.]\n> "), "refuse")

    assert chatting(short_tmp, link, you, play) == 0


def test_the_services_end_ends_the_chat(short_tmp: Path) -> None:
    link, you = ScriptedLink(found=session()), at_terminal()

    async def play() -> None:
        await until(you.shows("> "), "show the prompt")
        link.stream.messages.put_nowait(None)
        await until(you.shows(ENDED), "end")

    assert chatting(short_tmp, link, you, play) == 1


def test_a_session_on_the_phone_is_refused(short_tmp: Path) -> None:
    link, you = ScriptedLink(found=session(reply_place="phone")), at_terminal()
    assert chatting(short_tmp, link, you, nothing) == 1
    assert you.errors.getvalue() == f"{ON_TELEGRAM}\n"
    assert link.acts == []


def test_a_helpers_session_is_refused_with_its_root(short_tmp: Path) -> None:
    link, you = ScriptedLink(found=session(parent="s-root")), at_terminal()
    assert chatting(short_tmp, link, you, nothing) == 1
    assert you.errors.getvalue() == (
        NOT_A_ROOT.format(id=SESSION, root="s-root") + "\n"
    )


def test_a_private_chat_on_a_session_that_is_not_private_is_refused(
    short_tmp: Path,
) -> None:
    link, you = ScriptedLink(found=session(private=False)), at_terminal()
    assert chatting(short_tmp, link, you, nothing, private=True) == 1
    assert you.errors.getvalue() == NOT_PRIVATE.format(id=SESSION) + "\n"


def test_a_session_not_there_is_refused_with_how_to_start_one(
    short_tmp: Path,
) -> None:
    # A chat by itself starts a session under a new id, so the words must
    # say that the service does not.
    gone = refusal("no_such", "There is no session s-made-up.")
    link, you = ScriptedLink(found=gone), at_terminal()
    assert chatting(short_tmp, link, you, nothing) == 1
    assert you.errors.getvalue() == NO_SUCH_SESSION.format(id=SESSION) + "\n"
    assert link.acts == []


def test_another_refusal_of_the_session_is_said_in_the_services_words(
    short_tmp: Path,
) -> None:
    unread = refusal("not_offered", "This service does not offer session.get.")
    link, you = ScriptedLink(found=unread), at_terminal()
    assert chatting(short_tmp, link, you, nothing) == 1
    assert you.errors.getvalue() == "This service does not offer session.get.\n"


def test_a_service_that_refuses_the_hello_is_said_so(short_tmp: Path) -> None:
    starting = refusal("not_ready", "The service is starting.")
    link, you = ScriptedLink(hello_refused=starting), at_terminal()
    assert chatting(short_tmp, link, you, nothing) == 1
    assert you.errors.getvalue() == "The service is starting.\n"


def test_with_no_service_the_chat_runs_by_itself(short_tmp: Path) -> None:
    you = at_terminal()
    try:
        code = asyncio.run(you.chat(short_tmp / SOCKET_FILE, SESSION))
    finally:
        you.keyboard.done()
    assert code is None
    assert you.screen.getvalue() == ""


def test_a_line_out_when_the_service_goes_is_said_maybe_not_to_have_reached_it(
    short_tmp: Path,
) -> None:
    link, you = ScriptedLink(found=session(), held=asyncio.Event()), at_terminal()

    async def play() -> None:
        you.keyboard.type(b"Hello.\n")
        await until(lambda: link.calls() == ["session.send"], "send")
        link.stream.messages.put_nowait(None)
        await until(you.shows(NOT_REACHED), "say so")

    assert chatting(short_tmp, link, you, play) == 1


def test_a_line_cut_off_by_the_service_says_nothing_of_its_own(
    short_tmp: Path,
) -> None:
    cut: dict[str, JsonObject | Refusal] = {"session.send": connection_ended()}
    link, you = ScriptedLink(found=session(), answers=cut), at_terminal()

    async def play() -> None:
        you.keyboard.type(b"Hello.\n")
        await until(lambda: link.calls() == ["session.send"], "send")
        link.stream.messages.put_nowait(None)
        await until(you.shows(NOT_REACHED), "say so")

    assert chatting(short_tmp, link, you, play) == 1
    # The chat's end says it once, in its own words.
    assert connection_ended().message.text not in you.screen.getvalue()


def test_a_watch_the_service_refuses_is_said_so(short_tmp: Path) -> None:
    busy = refusal("not_ready", "The service is busy.")
    link = ScriptedLink(found=session(), watch_refused=busy)
    you = at_terminal()
    assert chatting(short_tmp, link, you, nothing) == 1
    assert you.errors.getvalue() == "The service is busy.\n"


def test_ctrl_c_stops_the_run_and_a_second_press_leaves(short_tmp: Path) -> None:
    link, you = ScriptedLink(found=session(state="working")), at_terminal()
    left: list[int | None] = []

    async def scene(path: Path) -> None:
        chat = asyncio.ensure_future(you.chat(path, SESSION))
        await until(ctrl_c_taken, "take Ctrl-C")
        signal.raise_signal(signal.SIGINT)
        await until(lambda: link.calls() == ["session.stop"], "stop")
        signal.raise_signal(signal.SIGINT)
        left.append(await chat)

    try:
        with_link(short_tmp, link, scene)
    finally:
        you.keyboard.done()
    assert left == [LEAVE_CODE]


def test_ctrl_c_at_the_prompt_ends_the_input(short_tmp: Path) -> None:
    link, you = ScriptedLink(found=session()), at_terminal()
    left: list[int | None] = []

    async def scene(path: Path) -> None:
        chat = asyncio.ensure_future(you.chat(path, SESSION))
        await until(you.shows("> "), "show the prompt")
        signal.raise_signal(signal.SIGINT)
        left.append(await chat)

    try:
        with_link(short_tmp, link, scene)
    finally:
        you.keyboard.done()
    assert left == [0]
    assert link.acts == []


def ctrl_c_taken() -> bool:
    """Say whether the chat's loop takes Ctrl-C now, so a press cannot end the test.

    `asyncio.run` takes it too, to cancel its task, so the loop's own
    handler is told apart by its name.
    """
    handler = signal.getsignal(signal.SIGINT)
    return getattr(handler, "__name__", "") == "_sighandler_noop"


async def nothing() -> None:
    return None
