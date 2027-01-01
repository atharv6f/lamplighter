"""A chat with the running service whose model makes the tool calls a test gives it."""

import asyncio
import itertools
import time
from collections.abc import Awaitable, Callable, Coroutine, Iterator, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from lamplighter.adapters import ScriptedReply
from lamplighter.adapters.owner_socket_client import OwnerSocketClient
from lamplighter.app.link import WireSources
from lamplighter.app.link.wire_connectors import ConnectorParts, wire_connectors
from lamplighter.app.link.wire_things import wire_things
from lamplighter.app.service import ServiceStores
from lamplighter.core import Things
from lamplighter.core.harness_texts import SECOND_READING_SYSTEM
from lamplighter.ports import (
    USER_MESSAGE,
    Failure,
    JsonObject,
    ModelRequest,
    NewEvent,
    ReasoningPart,
    TextPart,
    ToolCallPart,
    owner_wire,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal
from tests.owner_link.greeted import HELLO
from tests.owner_link.own_parts import no_accounts
from tests.run_history import History
from tests.service_kit import USAGE, Served, served, wired_to_watch
from tests.settings_text import GOOD
from tests.test_link_chat import with_service

# A service that broke answers nothing, so a scene has an end of its own.
SCENE_S = 30.0
LOOK = "look_at_lamplighter"
CHANGE = "change_lamplighter"

TOUCH: JsonObject = {"kind": "presence", "by": "touch_id"}

type Move = tuple[str, JsonObject] | str


def look(page: str, **more: Any) -> Move:
    """Give the call that looks at a page."""
    return LOOK, {"page": page, **more}


def change(do: str, what: str, to: str | None = None) -> Move:
    """Give the call that makes a change."""
    return CHANGE, {"do": do, "what": what, **({} if to is None else {"to": to})}


@dataclass
class Script:
    """The model: it plays each move in turn, and says "Done." after the last.

    `asked` is what it says, after some thinking, when your words are read again.
    `at_once` holds what it says there first, with no thinking. `read_again` keeps
    the text of each such request.
    """

    moves: list[Move]
    asked: bool | None = True
    at_once: list[str] = field(default_factory=list[str])
    read_again: list[str] = field(default_factory=list[str])

    def __call__(self, request: ModelRequest) -> ScriptedReply:
        """Give the reply to one request."""
        if request.system == (SECOND_READING_SYSTEM,):
            part = request.messages[0].parts[0]
            assert isinstance(part, TextPart)
            self.read_again.append(part.text)
            if self.at_once:
                at_once = TextPart(text=self.at_once.pop(0))
                return ScriptedReply((at_once,), "end", USAGE)
            said = {
                True: "As asked.\nYes.",
                False: "It is not asked.\nno",
                None: "Hm.",
            }[self.asked]
            thought = ReasoningPart("Is it asked for?", "made-up", {})
            return ScriptedReply((thought, TextPart(text=said)), "end", USAGE)
        move = self.moves.pop(0) if self.moves else "Done."
        if isinstance(move, str):
            return ScriptedReply((TextPart(text=move),), "end", USAGE)
        name, arguments = move
        call = ToolCallPart(f"call-{len(self.moves)}", name, arguments)
        return ScriptedReply((call,), "tool_calls", USAGE)


@dataclass
class Talk:
    """You at the app, on a real socket."""

    client: OwnerSocketClient
    made: Served
    # How long a run may take before it is taken for one that will never rest.
    wait_s: float
    requests: Iterator[int] = field(default_factory=itertools.count)

    async def read[T](self, call: str, gives: type[T], **params: Any) -> T:
        """Give what a read answers."""
        found = await self.client.read(call, params)
        assert not isinstance(found, Refusal), found
        record = owner_wire.read_result(gives, found)
        assert isinstance(record, gives), record
        return record

    async def act(self, call: str, **params: Any) -> JsonObject | Refusal:
        """Do an act under a new request id."""
        request = f"you-{next(self.requests)}"
        return await self.client.act(call, {**params, "request_id": request})

    async def touch(self, call: str, **params: Any) -> JsonObject:
        """Do an act that asks for your touch, and give it."""
        request = f"you-{next(self.requests)}"
        asked = await self.client.act(call, {**params, "request_id": request})
        assert isinstance(asked, Refusal), asked
        assert asked.challenge is not None, asked
        confirm = {
            "challenge": asked.challenge.id,
            "proof": TOUCH,
        }
        done = await self.client.act(
            call, {**params, "request_id": request, "confirm": confirm}
        )
        assert not isinstance(done, Refusal), done
        return done

    async def start(self, text: str, **more: Any) -> str:
        """Start a chat, wait until its run rests, and give its id."""
        found = await self.act("session.start", text=text, **more)
        assert not isinstance(found, Refusal), found
        session = found["session"]
        chat = session["id"] if isinstance(session, dict) else session
        assert isinstance(chat, str)
        await self.rests(chat)
        return chat

    async def say(self, chat: str, text: str) -> None:
        """Write another message in the chat, and wait until it rests."""
        found = await self.act("session.send", session=chat, text=text)
        assert not isinstance(found, Refusal), found
        await self.rests(chat)

    async def rests(self, chat: str) -> None:
        """Wait until nothing goes on in the chat, or it waits for you."""
        deadline = time.monotonic() + self.wait_s
        while True:
            found = await self.read(
                "session.get", records.SessionGetReturns, session=chat
            )
            if found.session.state in ("idle", "asking"):
                return
            assert time.monotonic() < deadline, found.session
            await asyncio.sleep(0.01)

    async def items(self, chat: str) -> tuple[records.Item, ...]:
        """Give the chat as it is drawn."""
        found = await self.read(
            "session.timeline", records.SessionTimelineReturns, session=chat
        )
        return found.items

    async def steps(self, chat: str) -> list[records.StepItem]:
        """Give the chat's steps, in their order."""
        return [
            each
            for each in await self.items(chat)
            if isinstance(each, records.StepItem)
        ]

    async def question(self, chat: str) -> records.Question:
        """Give the one question the chat waits on."""
        [asked] = [
            each
            for each in await self.items(chat)
            if isinstance(each, records.Question) and each.ending is None
        ]
        return asked

    async def answer(
        self, chat: str, answer: records.Answer, *, touched: bool = False
    ) -> JsonObject | Refusal:
        """Answer the chat's question, and wait until it rests."""
        asked = await self.question(chat)
        proof = {"proof": TOUCH} if touched else {}
        given = {"question": asked.id, "answer": answer, "shown": asked.shown}
        found = await self.act("question.answer", **given, **proof)
        if not isinstance(found, Refusal):
            await self.rests(chat)
        return found

    async def undoable(self, chat: str) -> records.UndoPlan:
        """Give what an undo of the whole chat would put back."""
        found = await self.read(
            "undo.plan", records.UndoPlanReturns, session=chat, all=True
        )
        return found.plan

    async def undo(self, chat: str) -> JsonObject | Refusal:
        """Undo all the chat changed, on a press."""
        plan = await self.undoable(chat)
        return await self.act("undo.apply", session=chat, plan_hash=plan.plan_hash)

    async def results(self, chat: str) -> list[str]:
        """Give what the model was told by each step."""
        told: list[str] = []
        for step in await self.steps(chat):
            found = await self.read(
                "run.step", records.RunStepReturns, session=chat, step=step.id
            )
            told.append("" if found.result is None else found.result.text)
        return told


type Before = Callable[[ServiceStores], Coroutine[Any, Any, None]]


def play[T](
    folder: Path,
    script: Script | Sequence[Move],
    scene: Callable[[Talk], Awaitable[T]],
    accounts: ConnectorParts | None = None,
    settings: str = GOOD,
    before: Before | None = None,
) -> T:
    """Run the service with the model of `script`, and play `scene` as you.

    `accounts` are the connected accounts. Without them there are none.
    `settings` is the text of your settings file, in use as it is. `before` saves
    what is there already when the service starts.
    """
    model = script if isinstance(script, Script) else Script(list(script))
    made = served(folder, model, paired=False)
    return play_served(made, scene, accounts, settings, before)


def play_served[T](
    made: Served,
    scene: Callable[[Talk], Awaitable[T]],
    accounts: ConnectorParts | None = None,
    settings: str = GOOD,
    before: Before | None = None,
    within_s: float = SCENE_S,
) -> T:
    """Do what `play` does with a service made already, within `within_s`."""
    made = _with_accounts(wired_to_watch(made, settings), accounts or no_accounts())
    if before is not None:
        stores = made.parts.open_stores(made.folder)
        assert not isinstance(stores, Failure), stores
        asyncio.run(before(stores))
        stores.connection.close()

    async def at(path: Path) -> T:
        client = OwnerSocketClient(path)
        try:
            greeted = await client.hello(HELLO)
            assert not isinstance(greeted, Refusal), greeted
            talk = Talk(client, made, within_s / 3)
            return await asyncio.wait_for(scene(talk), within_s)
        finally:
            await client.close()

    return with_service(made, at)


async def save_history(stores: ServiceStores, history: History) -> None:
    """Save a chat that is there when the service starts."""
    events = tuple(
        NewEvent(
            each.type,
            each.v,
            each.payload,
            each.at,
            each.run_id,
            each.step,
            event_id=each.event_id if each.type == USER_MESSAGE else None,
        )
        for each in history.events
    )
    saved = await stores.stores.log.append(history.session, events, 0)
    assert not isinstance(saved, Failure), saved


def _with_accounts(made: Served, accounts: ConnectorParts) -> Served:
    # Their files stand in folders of their own, which two of the parts read.
    def wire(sources: WireSources) -> ConnectorParts:
        del sources
        return accounts

    def things(sources: WireSources) -> Things:
        config = sources.config
        there = replace(
            config,
            context=replace(config.context, own_dir=accounts.own_dir),
            store=replace(config.store, dir=accounts.store_dir),
        )
        return wire_things(replace(sources, config=there))

    wiring = made.parts.wiring
    assert wiring is not None
    mine = (wire_connectors, wire_things)
    others = tuple(each for each in wiring.wires if each not in mine)
    wired = replace(wiring, wires=(*others, things, wire))
    return replace(made, parts=replace(made.parts, wiring=wired))
