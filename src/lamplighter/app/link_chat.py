"""`lamplighter chat` through the running service, over the owner link.

The chat is a client of the link, as the app is. Your lines are sent
with `session.send`, or `session.start` for a new session, and the
service's watch brings the session's replies, questions and steps, which
the terminal draws as lines. A typed yes or no answers the open question
by its id, and a strong yes takes the question's code.
"""

import asyncio
import signal
from collections.abc import Callable
from contextlib import aclosing
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from lamplighter.adapters import OwnerSocketClient, TerminalChannel
from lamplighter.app.link_chat_lines import (
    RunProgress,
    ended_line,
    question_out,
    reply_out,
    strong_line,
)
from lamplighter.app.link_hello import greeted
from lamplighter.core import MAC_CHANNEL
from lamplighter.ports import JsonObject, Outbound, owner_wire, session_id_for
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, Watch, connection_ended

NOT_REACHED = (
    "[That line may not have reached the service. Type it again if it did not.]"
)
ENDED = "[The service ended this chat.]"
NOT_A_ROOT = (
    "Session {id} is a sub-run of session {root}, which carries it on."
    " Carry that one on with: lamplighter chat --session {root}"
)
PRIVATE_LINE = (
    "This session is private: only models on this Mac read it. Private does not"
    " stop a web search or a page read."
)
ON_TELEGRAM = "This session is on Telegram. Carry it on there."
NO_SUCH_SESSION = (
    "The service has no session {id}, and it names each new session itself."
    " Start one with: lamplighter chat"
)
NOT_PRIVATE = (
    "Session {id} is not private, and a session's privacy is set when it starts."
    " Carry it on without --private, or start a private one."
)
KEPT = "[Safe mode keeps your message. It runs once safe mode ends.]"
LEAVE_CODE = 130
# The states in which the session waits for you, so the prompt is shown.
# One whose message safe mode keeps takes more lines, kept the same way.
_SETTLED = ("idle", "asking", "kept")
_YES_OR_NO = ("yes", "no")


@dataclass(frozen=True)
class ChatTalk:
    """What the chat talks through.

    `terminal()` makes what reads your lines and draws the chat, once the
    service has answered: with none there, a command that needs one ends
    with no terminal made. Only the text of what it reads is sent, so the
    session it is made for does not matter. `request_id` gives the id of
    each act.
    """

    terminal: Callable[[], TerminalChannel]
    writer: TextIO
    errors: TextIO
    request_id: Callable[[], str]


@dataclass(frozen=True)
class NewSession:
    """The act a new session starts with, as your first line is sent.

    `params(text, request_id)` gives the act's params. Every act that
    starts a session on the Mac names it from its request id, so the chat
    knows the session before the answer comes.
    """

    call: str
    private: bool
    params: Callable[[str, str], JsonObject]


async def chat_over_link(
    path: Path, session_id: str | None, private: bool, talk: ChatTalk
) -> int | None:
    """Talk to the session through the service, or give None when none answers.

    With no session id a new session starts with your first line, and its
    id is shown then. A session on the phone, a helper's session, or a
    private chat on a session that is not private is refused, with 1.
    """
    if session_id is None:
        return await start_over_link(path, _plain(private), talk)
    link = OwnerSocketClient(path)
    try:
        said = await greeted(link)
        if isinstance(said, Refusal):
            return None
        if said is not None:
            return _refused(said, talk)
        session = await _session(link, session_id)
        if isinstance(session, str):
            return _refused(session, talk)
        if private and not session.private:
            return _refused(NOT_PRIVATE.format(id=session.id), talk)
        return await _talk(link, session, talk)
    finally:
        await link.close()


async def start_over_link(path: Path, new: NewSession, talk: ChatTalk) -> int | None:
    """Talk to a new session that `new` starts with your first line.

    Gives None when no service answers, and 1 when it refuses the chat.
    """
    link = OwnerSocketClient(path)
    try:
        said = await greeted(link)
        if isinstance(said, Refusal):
            return None
        if said is not None:
            return _refused(said, talk)
        return await _talk(link, new, talk)
    finally:
        await link.close()


async def review_over_link(
    path: Path,
    params: Callable[[str], records.CodeReviewParams],
    talk: ChatTalk,
) -> int | None:
    """Start a review, which needs no words of yours, and talk to its session.

    `params(request_id)` gives the review's params. Gives None when no
    service answers, and 1 when it refuses the review.
    """
    link = OwnerSocketClient(path)
    try:
        said = await greeted(link)
        if isinstance(said, Refusal):
            return None
        if said is not None:
            return _refused(said, talk)
        # The watch opens first, so nothing of the new session is missed.
        watch = await link.watch(None)
        if isinstance(watch, Refusal):
            return _refused(watch.message.text, talk)
        asked = params(talk.request_id())
        found = await link.act("code.review", owner_wire.to_wire(asked))
        if isinstance(found, Refusal):
            return _refused(found.message.text, talk)
        started = owner_wire.read_result(records.CodeReviewReturns, found)
        if not isinstance(started, records.CodeReviewReturns):
            return _refused(ENDED, talk)
        talk.writer.write(f"Session {started.session.id}\n")
        talk.writer.flush()
        return await _LinkChat(link, talk, started.session).talk(watch)
    finally:
        await link.close()


async def _talk(
    link: OwnerSocketClient, opening: records.Session | NewSession, talk: ChatTalk
) -> int:
    watch = await link.watch(None)
    if isinstance(watch, Refusal):
        return _refused(watch.message.text, talk)
    return await _LinkChat(link, talk, opening).talk(watch)


def _plain(private: bool) -> NewSession:
    # A chat's own session, which your first line starts.
    def params(text: str, request_id: str) -> JsonObject:
        start = records.SessionStartParams(
            text=text, private=private, request_id=request_id
        )
        return owner_wire.to_wire(start)

    return NewSession("session.start", private, params)


async def _session(link: OwnerSocketClient, session_id: str) -> records.Session | str:
    """Give the session a chat may carry on, or the words that say why not."""
    params = records.SessionGetParams(session=session_id)
    found = await link.read("session.get", owner_wire.to_wire(params))
    if isinstance(found, Refusal) and found.reason == "no_such":
        # A chat by itself starts a session under the id you give, but
        # the service makes the id of every session it starts.
        return NO_SUCH_SESSION.format(id=session_id)
    if isinstance(found, Refusal):
        return found.message.text
    got = owner_wire.read_result(records.SessionGetReturns, found)
    if not isinstance(got, records.SessionGetReturns):
        return ENDED
    session = got.session
    if session.parent is not None:
        # Nothing a helper says is shown but in its root's chat.
        return NOT_A_ROOT.format(id=session.id, root=session.parent)
    if session.reply_place == "phone":
        return ON_TELEGRAM
    return session


class _LinkChat:
    # One chat: your lines go to the service as acts, and what the watch
    # brings of the session is drawn.

    def __init__(
        self,
        link: OwnerSocketClient,
        talk: ChatTalk,
        opening: records.Session | NewSession,
    ) -> None:
        self._link = link
        self._talk = talk
        self._terminal = talk.terminal()
        self._opening = opening
        session = opening if isinstance(opening, records.Session) else None
        self._session = session
        self._private = opening.private
        # The session's id is known before its start is answered, so what
        # the watch brings of it is never missed.
        self._own: str | None = None if session is None else session.id
        self._helpers: set[str] = set()
        self._questions: dict[str, records.Question] = {}
        self._drawn: set[str] = set()
        self._ended_shown: set[str] = set()
        self._progress = RunProgress()
        self._working_runs: set[str] = set()
        self._at_prompt = False
        self._prompt_due = True
        self._pressed = False
        self._sending = False
        self._cut_off = False
        self._leaving = asyncio.Event()
        self._input_ended = asyncio.Event()
        # The loop keeps only a weak reference to a task, so a stop that
        # Ctrl-C began is held here until it is done.
        self._stopping: set[asyncio.Task[None]] = set()

    async def talk(self, watch: Watch) -> int:
        # Until the input ends, or the service goes, or a second Ctrl-C
        # leaves. Every line is saved before its send returns, so the
        # input's end leaves nothing unsaved behind.
        if self._private:
            self._terminal.show_line(PRIVATE_LINE)
        await self._attached(watch.snapshot)
        self._prompt_if_due()
        loop = asyncio.get_running_loop()
        loop.add_signal_handler(signal.SIGINT, self._ctrl_c)
        typing = asyncio.ensure_future(self._your_lines())
        showing = asyncio.ensure_future(self._changes(watch))
        leaving = asyncio.ensure_future(self._leaving.wait())
        ended = asyncio.ensure_future(self._input_ended.wait())
        try:
            await asyncio.wait(
                {typing, showing, leaving, ended},
                return_when=asyncio.FIRST_COMPLETED,
            )
            if leaving.done():
                return LEAVE_CODE
            if typing.done() or ended.done():
                return 0
            unsure = self._sending or self._cut_off
            self._terminal.show_line(NOT_REACHED if unsure else ENDED)
            return 1
        finally:
            loop.remove_signal_handler(signal.SIGINT)
            for task in (typing, showing, leaving, ended):
                task.cancel()
            await asyncio.wait({typing, showing, leaving, ended})

    async def _attached(self, snapshot: records.WatchOpenReturns) -> None:
        # What waits for you as you attach: the newest run's replies, and
        # a question still open, which was shown before.
        if self._own is None:
            return
        await self._newest_replies(self._own)
        for question in snapshot.questions:
            if self._is_ours(question.session, question.parent):
                self._questions[question.id] = question
                self._drawn.add(question.id)
                await self._show(question_out(self._own, question, again=True))

    async def _newest_replies(self, session_id: str) -> None:
        params = records.SessionTimelineParams(session=session_id)
        found = await self._link.read("session.timeline", owner_wire.to_wire(params))
        if isinstance(found, Refusal):
            return
        page = owner_wire.read_result(records.SessionTimelineReturns, found)
        if not isinstance(page, records.SessionTimelineReturns):
            return
        newest = [
            place
            for place, item in enumerate(page.items)
            if isinstance(item, records.MessageItem)
        ]
        since = newest[-1] + 1 if newest else 0
        for item in page.items[since:]:
            if isinstance(item, records.ReplyItem):
                await self._reply(item)

    async def _your_lines(self) -> None:
        async with aclosing(self._terminal.receive()) as typed:
            async for inbound in typed:
                self._at_prompt = False
                if inbound.kind == "command":
                    await self._stop()
                else:
                    await self._line(inbound.text)
                # A line answered here, as a refusal is, gives the prompt
                # back. One the service took waits for what its run brings.
                self._prompt_if_due()

    async def _line(self, text: str) -> None:
        question = self._open_question()
        typed = text.strip(" \t")
        if question is not None and typed.lower() in _YES_OR_NO:
            await self._answer(question, typed.lower())
            return
        if question is not None and question.code == typed:
            await self._answer(question, "yes", records.CodeProof(code=typed))
            return
        await self._send(text)

    async def _answer(
        self,
        question: records.Question,
        word: str,
        proof: records.CodeProof | None = None,
    ) -> None:
        if word == "yes" and question.level == "strong" and proof is None:
            # A strong yes takes the code, so a yes typed by habit runs nothing.
            self._lines([f"[{strong_line(question)}]"])
            return
        params = records.QuestionAnswerParams(
            question=question.id,
            answer="yes" if word == "yes" else "no",
            shown=question.shown,
            proof=proof,
            request_id=self._talk.request_id(),
        )
        found = await self._act("question.answer", owner_wire.to_wire(params))
        if isinstance(found, Refusal):
            self._said(found)

    async def _send(self, text: str) -> None:
        request_id = self._talk.request_id()
        if self._own is None:
            found = await self._start(text, request_id)
        else:
            send = records.SessionSendParams(
                session=self._own, text=text, request_id=request_id
            )
            found = await self._act("session.send", owner_wire.to_wire(send))
        if isinstance(found, Refusal):
            self._said(found)
        elif found.get("kept") is True:
            self._lines([KEPT])

    async def _start(self, text: str, request_id: str) -> JsonObject | Refusal:
        opening = self._opening
        # Only a chat that opened with a new session has none yet.
        assert isinstance(opening, NewSession), opening
        self._own = session_id_for(MAC_CHANNEL, request_id)
        found = await self._act(opening.call, opening.params(text, request_id))
        effect = found.effect if isinstance(found, Refusal) else "done"
        if effect == "done":
            # A start refused once saved, as at a cap, made the session.
            self._talk.writer.write(f"Session {self._own}\n")
            self._talk.writer.flush()
        elif effect == "none":
            # Nothing was saved, so the next line starts the session.
            self._own = None
        return found

    async def _stop(self) -> None:
        session = self._session
        if session is None or session.run is None or session.state == "idle":
            return
        params = records.SessionStopParams(
            session=session.id, run=session.run, request_id=self._talk.request_id()
        )
        found = await self._act("session.stop", owner_wire.to_wire(params))
        if isinstance(found, Refusal):
            self._said(found)

    async def _act(self, call: str, params: JsonObject) -> JsonObject | Refusal:
        # While an act is out, the service's end may cut it off, and then
        # nothing says whether it was saved.
        self._sending = True
        try:
            found = await self._link.act(call, params)
        finally:
            self._sending = False
        self._cut_off = self._cut_off or found == connection_ended()
        return found

    def _said(self, refused: Refusal) -> None:
        if refused == connection_ended():
            # The watch's end says the service went, as the chat ends.
            return
        self._lines([f"[{refused.message.text}]"])

    async def _changes(self, watch: Watch) -> None:
        while (message := await watch.stream.next()) is not None:
            if isinstance(message, records.WatchChangesParams):
                for change in message.changes:
                    await self._change(change)
                self._prompt_if_due()

    async def _change(self, change: records.Change) -> None:
        match change:
            case records.SessionChange(session=session):
                self._session_seen(session)
            case records.RunChange(run=run):
                self._run_seen(run)
            case records.ItemChange(session=session_id, item=item):
                if self._is_ours(session_id, None) or session_id in self._helpers:
                    await self._item(session_id, item)
            case _:
                return

    def _session_seen(self, session: records.Session) -> None:
        if session.parent is not None and session.parent == self._own:
            self._helpers.add(session.id)
        if session.id != self._own:
            return
        before = None if self._session is None else self._session.state
        self._session = session
        if session.state != before:
            self._prompt_due = True

    def _run_seen(self, run: records.Run) -> None:
        if run.session != self._own:
            return
        if run.state == "working":
            self._working_runs.add(run.id)
        else:
            self._working_runs.discard(run.id)
        self._lines(self._progress.run_began(run))

    async def _item(self, session_id: str, item: records.Item) -> None:
        match item:
            case records.ReplyItem() if session_id == self._own:
                await self._reply(item)
            case records.Question():
                await self._question(item)
            case records.StepItem() if session_id == self._own:
                working = item.run in self._working_runs
                self._lines(self._progress.step_seen(item, working))
            case _:
                return

    async def _reply(self, reply: records.ReplyItem) -> None:
        if reply.id in self._drawn or self._own is None:
            return
        self._drawn.add(reply.id)
        await self._show(reply_out(self._own, reply))
        if reply.out_id is not None:
            await self._receipt(reply.out_id)

    async def _question(self, question: records.Question) -> None:
        if question.ending is not None:
            self._questions.pop(question.id, None)
            self._ended(question)
            return
        self._questions[question.id] = question
        if question.id in self._drawn or self._own is None:
            return
        self._drawn.add(question.id)
        await self._show(question_out(self._own, question, again=False))

    def _ended(self, question: records.Question) -> None:
        # Said once, and only for a question this chat showed: its ending
        # may come again with the run's later changes.
        line = ended_line(question)
        shown = question.id in self._drawn and question.id not in self._ended_shown
        if line is None or not shown:
            return
        self._ended_shown.add(question.id)
        self._lines([line])

    async def _receipt(self, out_id: str) -> None:
        # The first receipt marks the row sent. One that does not reach the
        # service leaves the row waiting, so the next chat shows it again.
        params = records.DeliveryShownParams(
            out_id=out_id, request_id=self._talk.request_id()
        )
        await self._link.act("delivery.shown", owner_wire.to_wire(params))

    async def _show(self, out: Outbound) -> None:
        self._at_prompt = False
        self._prompt_due = True
        await self._terminal.send(out)

    def _lines(self, lines: list[str]) -> None:
        for line in lines:
            self._at_prompt = False
            self._prompt_due = True
            self._terminal.show_line(line)

    def _prompt_if_due(self) -> None:
        # The prompt says the session waits for you: after what a run
        # brought, once it settles, and at the start of a new session.
        if not self._prompt_due or self._at_prompt:
            return
        # A session started here is not seen until the watch brings it, and
        # until then it may be working.
        session = self._session
        settled = session is not None and session.state in _SETTLED
        if self._own is not None and not settled:
            return
        self._prompt_due = False
        self._at_prompt = True
        self._pressed = False
        self._terminal.show_prompt()

    def _open_question(self) -> records.Question | None:
        if not self._questions:
            return None
        return max(self._questions.values(), key=lambda question: question.at)

    def _is_ours(self, session_id: str, parent: str | None) -> bool:
        own = self._own
        return own is not None and own in (session_id, parent)

    def _ctrl_c(self) -> None:
        # As in a chat of its own: at the prompt the input ends, during a
        # run the first press stops it, and a second press leaves at once.
        if self._at_prompt:
            self._input_ended.set()
        elif self._pressed:
            self._leaving.set()
        else:
            self._pressed = True
            stopping = asyncio.ensure_future(self._stop())
            self._stopping.add(stopping)
            stopping.add_done_callback(self._stopping.discard)


def _refused(message: str, talk: ChatTalk) -> int:
    print(message, file=talk.errors)
    return 1
