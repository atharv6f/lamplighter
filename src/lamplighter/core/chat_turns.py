"""A saved chat as numbered turns, and what a message that links it shows. Pure.

A turn is one finished run: what you said in it, one line for each step, and
the reply. A run that is still open is no turn yet, and a part you replaced
is none any more.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import cast

from lamplighter.core.event_types import REPLY_READY, TOOL_INTENT, TOOL_RESULT
from lamplighter.core.job_runs import brief_alone
from lamplighter.core.live_path import live_path
from lamplighter.core.reply_footer import above_footer
from lamplighter.core.result_fit import fit
from lamplighter.core.session_files import files_of
from lamplighter.core.session_images import own_images
from lamplighter.core.session_links import links_of
from lamplighter.core.taint import holds_outside_text
from lamplighter.core.user_message import with_picked
from lamplighter.ports import (
    RUN_END,
    USER_MESSAGE,
    Event,
    JsonObject,
    JsonValue,
    ThingName,
    output_id,
    thing_link,
)

# The most of the turns between the first and the newest that are listed, and
# how much of each. Told where a thing was talked about, a model reads that
# turn instead of saying it isn't there.
_MOST_LISTED = 100
_LISTED_CHARS = 100
# A line of the list with its number.
_LISTED_LINE = _LISTED_CHARS + 10


@dataclass(frozen=True, slots=True)
class ChatStep:
    """One tool call of a turn: the tool, what it was called on, and its result."""

    tool: str
    target: str
    text: str


@dataclass(frozen=True, slots=True)
class ChatTurn:
    """One finished run of a chat, numbered from 1.

    `ends_at` is the number of its last event. `outside` says that text from
    outside this Mac was in the chat by its end, so its reply may repeat some.
    """

    number: int
    day: str
    said: str
    steps: tuple[ChatStep, ...]
    reply: str
    ends_at: int
    outside: bool


@dataclass(frozen=True, slots=True)
class ShownChat:
    """What a message shows of a chat.

    `full_from` is the first of the newest turns in it, or None when no turn
    was left out.
    """

    text: str
    full_from: int | None


def turns_of(events: Sequence[Event]) -> tuple[ChatTurn, ...]:
    """Give the finished turns of the chat whose events these are, from its first."""
    turns: list[ChatTurn] = []
    open_run: dict[str, list[Event]] = {}
    outside = False
    for event in live_path(events):
        outside = outside or holds_outside_text(event)
        if event.run_id is None:
            continue
        run = open_run.setdefault(event.run_id, [])
        run.append(event)
        if event.type == RUN_END:
            turns.append(_turn(len(turns) + 1, run, outside))
            del open_run[event.run_id]
    return tuple(turns)


def in_full(turn: ChatTurn) -> str:
    """Give a turn in full: its number and day, both sides, a line for each step."""
    steps = "".join(
        f"[{step.tool} {step.target}, {len(step.text)} characters. Open it with"
        f" read_chat, turn={turn.number}, step={number}]\n"
        for number, step in enumerate(turn.steps, start=1)
    )
    said, reply = turn.said, turn.reply
    return f"Turn {turn.number}, {turn.day}\nUser: {said}\n{steps}You: {reply}\n\n"


def shown_chat(turns: Sequence[ChatTurn], room: int) -> ShownChat:
    """Give what a message shows of a chat in `room` characters.

    All of it when it fits. Else turn 1, which says what the chat is about, a
    list of how the turns between start, and the newest turns, which say how
    things stand. A turn too long for its place is cut in the middle.
    """
    whole = "".join(map(in_full, turns))
    if len(whole) <= room:
        return ShownChat(whole, None)
    if len(turns) == 1:
        return ShownChat(_cut(turns[0], room), None)
    first = _cut(turns[0], room // 4)
    newest = [_cut(turns[-1], room // 2)]
    left = room // 2 - len(newest[0])
    for turn in reversed(turns[1:-1]):
        text = in_full(turn)
        if len(text) > left:
            break
        newest.insert(0, text)
        left -= len(text)
    between = turns[1 : len(turns) - len(newest)]
    listed = _listed(between, room - len(first) - sum(map(len, newest)))
    full_from = turns[-len(newest)].number if between else None
    return ShownChat(f"{first}{listed}{''.join(newest)}", full_from)


def _turn(number: int, run: Sequence[Event], outside: bool) -> ChatTurn:
    said = [_said(e.payload) for e in run if e.type == USER_MESSAGE]
    replies = [e.payload for e in run if e.type == REPLY_READY]
    return ChatTurn(
        number=number,
        day=_day(run),
        said="\n".join(said),
        steps=_steps(run),
        reply=_reply(replies[-1]) if replies else "",
        ends_at=run[-1].seq,
        outside=outside,
    )


def _said(payload: JsonObject) -> str:
    # What came with the words is named, never repeated. A linked thing is
    # given by its link alone: its name may be a private chat's, which this
    # chat's own reader may not be told.
    text = with_picked(payload, str(payload.get("text")))
    lines = [brief_alone(text) if payload.get("job_id") is not None else text]
    lines.extend("[an image]" for _ in own_images(payload))
    lines.extend(
        f"[the file {sent.file.name}, {sent.file.characters} characters. Read it with"
        f" read_output, id={output_id(sent.file.text)}]"
        for sent in files_of(payload)
    )
    lines.extend(
        f"[linked {thing_link(ThingName(link.kind, link.id))}]"
        for link in links_of(payload)
    )
    return "\n".join(line for line in lines if line.strip())


def _reply(payload: JsonObject) -> str:
    footer = payload.get("footer")
    return above_footer(
        str(payload.get("text")), footer if isinstance(footer, str) else None
    )


def _day(run: Sequence[Event]) -> str:
    # The time you were told beside the message is in your own zone.
    for event in run:
        told = event.payload.get("told_time")
        if event.type == USER_MESSAGE and isinstance(told, str):
            return told.partition(",")[0]
    first = datetime.fromisoformat(run[0].at)
    return f"{first:%A} {first.day} {first:%B %Y}"


def _steps(run: Sequence[Event]) -> tuple[ChatStep, ...]:
    # A call the harness answered itself never ran, so it has no intent.
    calls = {e.payload.get("call_id"): e.payload for e in run if e.type == TOOL_INTENT}
    results = (e.payload for e in run if e.type == TOOL_RESULT)
    return tuple(
        ChatStep(
            tool=str(calls[result.get("call_id")].get("name")),
            target=_on_one_line(str(calls[result.get("call_id")].get("target") or "")),
            text=inner_text(str(result.get("text"))),
        )
        for result in results
        if result.get("call_id") in calls
    )


def inner_text(saved: str) -> str:
    """Give a saved result's own text, out of the JSON that outside text is kept in.

    The note beside it, which says where the whole of a cut text is, follows it.
    """
    try:
        wrapped = cast(JsonValue, json.JSONDecoder().raw_decode(saved)[0])
    except ValueError:
        return saved
    if not isinstance(wrapped, dict):
        return saved
    inner, note = wrapped.get("outside_text"), wrapped.get("note")
    if not isinstance(inner, str):
        return saved
    return f"{inner}\n\n{note}" if isinstance(note, str) else inner


def _cut(turn: ChatTurn, room: int) -> str:
    text = in_full(turn)
    if len(text) <= room:
        return text
    # Its steps are left to read_chat. Each side keeps its start and its end.
    bare = replace(turn, steps=())
    side = room // 2
    cuts = [fit(part, side) for part in (bare.said, bare.reply)]
    said, reply = (
        part if cut is None else cut.shown
        for part, cut in zip((bare.said, bare.reply), cuts, strict=True)
    )
    note = f"[This turn is cut. read_chat gives it whole, turn={turn.number}.]\n"
    return f"{in_full(replace(bare, said=said, reply=reply)).rstrip()}\n{note}\n"


def _listed(turns: Sequence[ChatTurn], room: int) -> str:
    most = min(_MOST_LISTED, room // _LISTED_LINE - 1)
    if not turns or most < 1:
        return ""
    every = -(-len(turns) // most)
    which = (
        "Each turn between them"
        if every == 1
        else f"One in every {every} turns between them"
    )
    lines = "".join(map(_line, turns[::every]))
    return f"{which}, by how the user's message starts:\n{lines}\n"


def _line(turn: ChatTurn) -> str:
    said = _on_one_line(turn.said)
    more = "..." if len(said) > _LISTED_CHARS else ""
    return f"{turn.number}. {said[:_LISTED_CHARS]}{more}\n"


def _on_one_line(text: str) -> str:
    return " ".join(text.split())
