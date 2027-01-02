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
from lamplighter.ports import Event, from_stored

# What makes two calls the same change.
type ChangeKey = tuple[str, str, str]


@dataclass(frozen=True, slots=True)
class SendRead:
    """What the reading of one text found, as `send_read` saves it.

    `place` is the argument that names where it goes, and `said_in` those that hold
    the text. `reasons` are why it is held, none for a text that may go out, and
    `told` what the reading wrote about it. With `may_rewrite` the model is told them
    and may write the text once more, unless an earlier hold used that up; without it
    you are asked at once. `only_new_words` says that nothing else holds it than words
    that weren't read. Such a hold doesn't use it up, so at most three texts are read
    for one place.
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
    only_new_words: bool = False


def reads_of_sends(events: Iterable[Event]) -> tuple[SendRead, ...]:
    """Give what each reading of a text that a job was to send found, oldest first."""
    return tuple(
        from_stored(SendRead, event.payload["read"])
        for event in events
        if event.type == SEND_READ
    )


def change_key(call: AnsweredCall) -> ChangeKey:
    """Give what makes an answered call the same change as another.

    One that you changed before your yes is still the change you were asked about.
    """
    return call_key(call.as_made)


def held_back(
    events: Sequence[Event], asked: Set[ChangeKey]
) -> dict[ChangeKey, tuple[AnsweredCall, ...]]:
    """Give each change of `asked` that was held, with those made in its place.

    `events` are those of one follow-up or of several. A change that ran or that you
    answered after it was held is not among them: its newest answer counts. Nor is one
    made in its place that was held too: nothing came of that one.
    """
    newest: dict[ChangeKey, AnsweredCall] = {}
    for call in answered_calls(events):
        newest[change_key(call)] = call
    found: dict[ChangeKey, tuple[AnsweredCall, ...]] = {}
    held = [read for read in reads_of_sends(events) if read.reasons]
    for read in held:
        there = {key: call for key, call in newest.items() if _went_there(call, read)}
        instead = tuple(
            call
            for key, call in there.items()
            if key not in asked and not any(_was_held(call, each) for each in held)
        )
        back = (key for key in asked & set(there) if _was_held(there[key], read))
        found.update(dict.fromkeys(back, instead))
    return found


def _was_held(call: AnsweredCall, read: SendRead) -> bool:
    # A rule of yours refuses with the same word, and such a call has no reading.
    return (
        call.harness == "denied"
        and _went_there(call, read)
        and text_in(call.as_made.arguments or {}, read.said_in) == read.text
    )


def _went_there(call: AnsweredCall, read: SendRead) -> bool:
    made = call.as_made
    to = place_in((made.arguments or {}).get(read.place))
    return (made.name, to) == (read.tool, read.to)
