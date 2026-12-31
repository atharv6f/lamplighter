"""What a message to you looks like on Telegram: its parts, stamp and buttons. Pure.

Telegram counts a message's length, and an entity's place, in UTF-16 code
units, so every count here is in those units.
"""

from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from lamplighter.core.shown_time import time_seen_on
from lamplighter.ports import ApprovalAsk, CodeReason, JsonObject, Stamp, approval_code

# The longest text one message may hold.
MOST_UNITS = 4_096
# The longest first part of a reply that goes on in a file.
MOST_FIRST_UNITS = 3_500
REPEAT_LINE = "(This may be a repeat.)"
FILE_LINE = "(The whole reply is in the file below.)"
FILE_NAME = "reply.txt"
# A reply seen within this of its sending is seen at once, and its stamp
# gives no wait.
_PROMPT_S = 5 * 60
_WHY: dict[CodeReason, str] = {
    "cannot_undo": "This cannot be undone",
    "outside_text": "This session has read text from outside",
    "standing_change": "This outlasts this session: a job, skill or open folder",
    "others_see": "Someone else will see this",
}


@dataclass(frozen=True, slots=True)
class Parts:
    """A message as it is sent: the text of the message, and the file after it.

    `file_text` is None when the whole text fits in the message.
    """

    message: str
    file_text: str | None


@dataclass(frozen=True, slots=True)
class Question:
    """A question as it is sent: its text, the entities in it, and its buttons."""

    text: str
    entities: tuple[JsonObject, ...]
    buttons: JsonObject


def units(text: str) -> int:
    """Give the length of the text in UTF-16 code units, as Telegram counts it."""
    return len(text.encode("utf-16-le")) // 2


def parts_of(text: str, stamp: str | None) -> Parts:
    """Split a reply or notice into one message, or a first part and a file.

    The stamp line ends the message, after an empty line, and is never in
    the file.
    """
    whole = text if stamp is None else f"{text}\n\n{stamp}"
    if units(whole) <= MOST_UNITS:
        return Parts(message=whole, file_text=None)
    first = f"{_first_part(text)}\n\n{FILE_LINE}"
    if stamp is not None:
        first = f"{first}\n\n{stamp}"
    return Parts(message=first, file_text=text)


def with_repeat_line(text: str, maybe_duplicate: bool) -> str:
    """Give the text with the line that says it may be a repeat, when it may."""
    return f"{REPEAT_LINE}\n{text}" if maybe_duplicate else text


def stamp_line(stamp: Stamp, zone: ZoneInfo, today: date) -> str:
    """Give the last line of a reply: when its message was sent and seen."""
    sent = time_seen_on(today, datetime.fromisoformat(stamp.sent_at), zone)
    seen = time_seen_on(today, datetime.fromisoformat(stamp.seen_at), zone)
    if stamp.job_id is not None:
        if stamp.catch_up:
            return f"(job {stamp.job_id}, due {sent}, ran {seen} as a catch-up)"
        return f"(job {stamp.job_id}, due {sent})"
    waited = datetime.fromisoformat(stamp.seen_at) - datetime.fromisoformat(
        stamp.sent_at
    )
    seconds = int(waited.total_seconds())
    if seconds <= _PROMPT_S:
        return f"(seen {seen})"
    return f"(seen {seen}, {_duration(seconds)} after you sent it)"


def question_of(
    ask: ApprovalAsk, maybe_duplicate: bool, zone: ZoneInfo, today: date
) -> Question:
    """Give a question with its buttons, or with only No when it needs the code.

    The lines of the summary that show the call's arguments are in one
    `pre` entity, so nothing in them is ever shown as a link.
    """
    closes = time_seen_on(today, datetime.fromisoformat(ask.expires_at), zone)
    aside = " A message you send sets it aside." if ask.message_sets_aside else ""
    if ask.only_on_mac:
        why = "It has more text than fits here"
        if ask.code_reason is not None:
            why = _WHY[ask.code_reason]
        how = (
            f"{why}. Say yes to it in the app on your Mac."
            f" Press No to refuse.{aside} Answer by {closes}."
        )
        row = [_button("No", f"n:{ask.approval_id}")]
    elif ask.code_reason is None:
        how = f"Press Yes to run it once, or No.{aside} Answer by {closes}."
        row = [
            _button("Yes", f"y:{ask.approval_id}"),
            _button("No", f"n:{ask.approval_id}"),
        ]
    else:
        other = " Any other message sets it aside." if ask.message_sets_aside else ""
        how = (
            f"{_WHY[ask.code_reason]}. To run it once, type"
            f" {approval_code(ask.approval_id)}. Press No to refuse.{other}"
            f" Answer by {closes}."
        )
        row = [_button("No", f"n:{ask.approval_id}")]
    head = with_repeat_line("", maybe_duplicate)
    text = f"{head}{ask.summary}\n{how}"
    return Question(
        text=text,
        entities=_argument_entities(head, ask.summary),
        buttons={"inline_keyboard": [row]},
    )


def _first_part(text: str) -> str:
    # Up to the last empty line that starts before the limit, or else the
    # longest start of the text within the limit that ends on a whole letter.
    cut = None
    place = text.find("\n\n")
    while place != -1 and units(text[:place]) < MOST_FIRST_UNITS:
        cut = place
        place = text.find("\n\n", place + 1)
    # An empty line at the very start would leave no first part at all.
    if cut:
        return text[:cut]
    end = 0
    used = 0
    for char in text:
        used += units(char)
        if used > MOST_FIRST_UNITS:
            break
        end += 1
    return text[:end]


def _argument_entities(head: str, summary: str) -> tuple[JsonObject, ...]:
    first, newline, arguments = summary.partition("\n")
    if not newline or not arguments:
        return ()
    offset = units(head) + units(first) + 1
    return ({"type": "pre", "offset": offset, "length": units(arguments)},)


def _button(text: str, data: str) -> JsonObject:
    return {"text": text, "callback_data": data}


def _duration(seconds: int) -> str:
    hours, minutes = divmod(seconds // 60, 60)
    return f"{hours} h {minutes} min" if hours else f"{minutes} min"
