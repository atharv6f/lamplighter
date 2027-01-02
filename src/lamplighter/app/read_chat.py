"""The `read_chat` tool: another of your chats, a few turns at a time."""

from collections.abc import Sequence
from dataclasses import replace

from lamplighter.app.readers import ChatReader
from lamplighter.core import Thing
from lamplighter.core.chat_turns import ChatTurn, in_full, turns_of
from lamplighter.core.sent_out_things import version_of_yes
from lamplighter.core.things import UNREADABLE
from lamplighter.ports import (
    Asker,
    DeletedStore,
    EventLog,
    Failure,
    JsonObject,
    LeftOut,
    Plan,
    ToolEntry,
    ToolResult,
    ToolSpec,
    may_know,
    thing_name,
)

READ_CHAT = "read_chat"
# What one call gives. Several turns fit, and it stays under what a result
# may hold, so nothing the model asked for is cut from the middle of it.
PAGE_CHARS = 12_000
MOST_FOUND = 12
MOST_FIND_CHARS = 200
_OUTPUT_CAP = 14_000
# A chat kept from this model, a deleted one and one that never was read the
# same, so the model can't find out which are kept from it.
NO_SUCH_CHAT = "No chat you may read has that id. Copy it from the link."
STEP_OF_WHICH = "Say which turn the step is in: give turn too."
_SPEC = ToolSpec(
    READ_CHAT,
    "Read a chat the user linked, or one search_chats found.",
    {
        "type": "object",
        "properties": {
            "chat": {"type": "string", "description": "The chat's id."},
            "turn": {
                "type": "integer",
                "minimum": 1,
                "description": "Read on from this turn.",
            },
            "find": {
                "type": "string",
                "minLength": 1,
                "maxLength": MOST_FIND_CHARS,
                "description": (
                    "List every turn that holds these words, newest first. Give"
                    " the one or two most likely to stand in the text, and try"
                    " others before you say it is not in the chat."
                ),
            },
            "step": {
                "type": "integer",
                "minimum": 1,
                "description": "With turn: open what this step gave.",
            },
        },
        "required": ["chat"],
        "additionalProperties": False,
    },
)


class ReadChat:
    """The one tool that reads a whole past chat. Satisfies ToolProvider."""

    def __init__(self, log: EventLog, deleted: DeletedStore, asker: Asker) -> None:
        """Read the chats in `log` for the runs `asker` is."""
        self._log = log
        self._reader = ChatReader(log, deleted)
        self._asker: Asker = asker

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the tool's entry: a read that stays on this Mac.

        A past chat may hold a page's words, or a reply written after one, so
        it counts as text from outside, but for a result that is marked clean.
        """
        return (
            ToolEntry(
                _SPEC,
                "read",
                _OUTPUT_CAP,
                taints=True,
                outward=False,
                outside=True,
                seen_by_others=False,
            ),
        )

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give `chat:<id>`."""
        del name
        return f"chat:{arguments.get('chat')}"

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Give turns of the chat from one on, those with some words, or one step."""
        del name, confirmed
        turns = await self._turns(str(arguments.get("chat")), version_of_yes(arguments))
        if isinstance(turns, Failure):
            return turns
        if turns is None:
            return _said(NO_SUCH_CHAT)
        if isinstance(turns, LeftOut):
            # You are told that it was left out, and the model is not.
            return replace(_said(NO_SUCH_CHAT), left_out=(turns,))
        turn, step = arguments.get("turn"), arguments.get("step")
        find = arguments.get("find")
        start = turn if isinstance(turn, int) else 1
        if isinstance(step, int):
            return _step(turns, turn, step)
        if isinstance(find, str):
            return _found(turns[start - 1 :], find)
        return _page(turns, start)

    async def _turns(
        self, chat_id: str, sent_out: str | None
    ) -> tuple[ChatTurn, ...] | LeftOut | None | Failure:
        # `sent_out` is the number of the chat's last event when you said to
        # send it to this session's model, though it is kept on this Mac.
        name = thing_name("chat", chat_id)
        if name is None:
            return None
        chat = await self._reader(name)
        if isinstance(chat, Failure):
            return UNREADABLE
        if not isinstance(chat, Thing):
            return None
        allowed = may_know(self._asker, chat.kept_here)
        if not allowed and sent_out is None:
            return LeftOut("chat", chat_id, chat.title)
        events = await self._log.read(chat_id, 0)
        if isinstance(events, Failure):
            return UNREADABLE
        turns = turns_of(events)
        if allowed or sent_out is None:
            return turns
        return tuple(turn for turn in turns if turn.ends_at <= int(sent_out))

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Refuse: the tool is a read, which has nothing to plan."""
        del arguments
        return ToolResult(f"{name} changes nothing.", is_error=True, effect="none")

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Refuse: the tool is a read, which is called."""
        del arguments, plan, confirmed
        return ToolResult(f"{name} changes nothing.", is_error=True, effect="none")

    async def check(self, probe: JsonObject) -> bool | None:
        """Give None: this tool changes nothing, so no probe is its own."""
        del probe
        return None


def _page(turns: Sequence[ChatTurn], start: int) -> ToolResult:
    if start > len(turns):
        return _said(_how_many(len(turns)))
    given = _fitting(turns[start - 1 :])
    end = given[-1].number
    more = end < len(turns)
    after = f"Give turn={end + 1} to read on." if more else "That is the end."
    head = f"[Turns {start} to {end} of {len(turns)}. {after}]\n"
    return _of_turns(head, given)


def _found(turns: Sequence[ChatTurn], find: str) -> ToolResult:
    # The marks a model puts around words, such as quotes, stand in no text.
    stripped = (word.strip("\"'.,;:?!()") for word in find.casefold().split())
    words = [word for word in dict.fromkeys(stripped) if word]
    held = {turn.number: _words_held(turn, words) for turn in turns}
    best = max(held.values(), default=0)
    if best == 0:
        return _said(f"No turn holds: {find}. Try other words for the same thing.")
    # Those that hold every word, or else those that hold the most of them.
    hits = [turn for turn in reversed(turns) if held[turn.number] == best]
    given = _fitting(hits[:MOST_FOUND])
    which = "all of" if best == len(words) else f"{best} of the {len(words)} words in"
    count = "1 turn holds" if len(hits) == 1 else f"{len(hits)} turns hold"
    only = "" if len(given) == len(hits) else f", the newest {len(given)} of them"
    return _of_turns(f"{count} {which}: {find}. Newest first{only}.\n\n", given)


def _words_held(turn: ChatTurn, words: Sequence[str]) -> int:
    text = f"{turn.said}\n{turn.reply}".casefold()
    return sum(word in text for word in words)


def _step(turns: Sequence[ChatTurn], turn: object, step: int) -> ToolResult:
    if not isinstance(turn, int):
        return _said(STEP_OF_WHICH)
    if turn > len(turns):
        return _said(_how_many(len(turns)))
    found = turns[turn - 1]
    if step > len(found.steps):
        count = "1 step" if len(found.steps) == 1 else f"{len(found.steps)} steps"
        return _said(f"Turn {turn} has {count}.")
    opened = found.steps[step - 1]
    head = f"[Turn {turn}, step {step}: {opened.tool} {opened.target}]\n"
    return ToolResult(
        f"{head}{opened.text}", is_error=False, effect="none", clean=not found.outside
    )


def _how_many(turns: int) -> str:
    return f"The chat has {turns} finished {'turn' if turns == 1 else 'turns'}."


def _fitting(turns: Sequence[ChatTurn]) -> list[ChatTurn]:
    # The first is always given. One too long for a result is cut, and saved
    # whole, as any tool's result is.
    given = [turns[0]]
    size = len(in_full(turns[0]))
    for turn in turns[1:]:
        size += len(in_full(turn))
        if size > PAGE_CHARS:
            break
        given.append(turn)
    return given


def _of_turns(head: str, turns: Sequence[ChatTurn]) -> ToolResult:
    text = head + "".join(map(in_full, turns))
    clean = not any(turn.outside for turn in turns)
    return ToolResult(text.rstrip(), is_error=False, effect="none", clean=clean)


def _said(text: str) -> ToolResult:
    # The harness's own words, or yours to it.
    return ToolResult(text, is_error=False, effect="none", clean=True)
