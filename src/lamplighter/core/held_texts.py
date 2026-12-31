"""What was found when a job's texts were read before they went out. Pure.

A text that was held is not settled yet: the model may write another in its place,
and until that one went out, or you answered, the first is still to be asked about.
"""

from collections.abc import Iterable, Sequence, Set
from dataclasses import dataclass

from lamplighter.core.answered_calls import AnsweredCall, answered_calls
from lamplighter.core.event_types import SEND_READ
from lamplighter.core.run_view import call_key
from lamplighter.core.send_call import place_in, text_in
from lamplighter.ports import Event, ToolCallPart, from_stored

# What makes two calls the same change.
type ChangeKey = tuple[str, str, str]


@dataclass(frozen=True, slots=True)
class SendRead:
    """What the reading of one text found, as `send_read` saves it.

    `place` is the argument that names where it goes, and `said_in` those that hold
    the text. `reasons` are why it is held, none for a text that may go out, and
    `told` what the reading wrote about it. With `may_rewrite` the model is told them
    and may write the text once more; without it you are asked at once.
    """

    call_id: str
    reply_seq: int
    tool: str
    place: str
    to: str
    text: str
    said_in: tuple[str, ...]
    reasons: tuple[str, ...] = ()
    told: tuple[str, ...] = ()
    may_rewrite: bool = True


def reads_of_sends(events: Iterable[Event]) -> tuple[SendRead, ...]:
    """Give what each reading of a text that a job was to send found, oldest first."""
    return tuple(
        from_stored(SendRead, event.payload["read"])
        for event in events
        if event.type == SEND_READ
    )


def change_key(call: AnsweredCall) -> ChangeKey:
    """Give what makes an answered call the same change as another."""
    return call_key(ToolCallPart(id="", name=call.name, arguments=call.arguments))


def held_back(
    events: Sequence[Event], asked: Set[ChangeKey]
) -> dict[ChangeKey, tuple[AnsweredCall, ...]]:
    """Give each change of `asked` that was held, with those made in its place.

    `events` are those of one follow-up or of several. A change that ran or that you
    answered after it was held is not among them: its newest answer counts.
    """
    newest: dict[ChangeKey, AnsweredCall] = {}
    for call in answered_calls(events):
        newest[change_key(call)] = call
    found: dict[ChangeKey, tuple[AnsweredCall, ...]] = {}
    for read in reads_of_sends(events):
        there = {
            key: call
            for key, call in newest.items()
            if call.name == read.tool
            and place_in(call.arguments.get(read.place)) == read.to
        }
        instead = tuple(call for key, call in there.items() if key not in asked)
        held = (
            key
            for key in asked & set(there)
            if there[key].harness == "denied"
            and read.reasons
            and text_in(there[key].arguments, read.said_in) == read.text
        )
        found.update(dict.fromkeys(held, instead))
    return found
