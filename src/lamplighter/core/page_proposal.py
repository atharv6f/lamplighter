"""What a page's button proposes to do in one of your accounts, as one call.

The page's script is a model's text, and its rows may hold words from outside. So it
fills in a short form and no more: each thing it may say is named here, and you see
all of it on the question's card. It can name no account, and nothing that the card
would not show.
"""

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import cast

from lamplighter.ports import HandedCall, JsonObject, SendPlace

_DAY_CHARS = len("2026-01-31")
# A list of addresses in one text would be one wrong address to Gmail, and a subject
# of two lines is none. Both are said before you are asked.
_ADDRESS = re.compile(r"[^\s,;<>]+@[^\s,;<>]+")
# Notion reads these as things that are there already, by their address, and a page
# should only add words.
_TAGS = re.compile(r"<\s*/?\s*(page|database|data-source|synced_block)", re.IGNORECASE)
_NOT_A_FORM = "What to do must be an object, such as {title: ..., text: ...}."
_NO_TIME = (
    "start and end must be written like 2026-01-31T09:30, or both like 2026-01-31"
    " for whole days."
)


@dataclass(frozen=True, slots=True)
class ProposalRefused:
    """Why a page's proposal can't be asked about, in words for who wrote the page."""

    why: str


@dataclass(frozen=True, slots=True)
class _Form:
    """What a page fills in for one place, and how that becomes the tool's call."""

    needs: tuple[str, ...]
    may_have: tuple[str, ...]
    call: Callable[[JsonObject], HandedCall | ProposalRefused]


def proposed_call(place: SendPlace, text: str) -> HandedCall | ProposalRefused:
    """Give the call that a page proposes for `place`, from the JSON text of its form.

    It names no account, so the app's main one is used until you pick another.
    """
    form = _FORMS.get(place)
    if form is None:
        return ProposalRefused(f"A page can use {', '.join(_FORMS)}.")
    filled = _read(text)
    if filled is None:
        return ProposalRefused(_NOT_A_FORM)
    allowed = (*form.needs, *form.may_have)
    if unknown := sorted(filled.keys() - set(allowed)):
        return ProposalRefused(
            f"{place} has no {', '.join(unknown)}. It takes {', '.join(allowed)}."
        )
    for name in form.needs:
        if not filled.get(name):
            return ProposalRefused(f"{place} needs {name}.")
    for name, value in filled.items():
        if name != _PEOPLE and not isinstance(value, str):
            return ProposalRefused(f"{name} must be text.")
    return form.call(filled)


def _read(text: str) -> JsonObject | None:
    try:
        value: object = json.loads(text)
        # Half of a letter, which a script can write, can't be sent or saved.
        json.dumps(value, ensure_ascii=False).encode("utf-8")
    except (ValueError, RecursionError):
        return None
    return cast(JsonObject, value) if isinstance(value, dict) else None


_PEOPLE = "to"


def _email(filled: JsonObject) -> HandedCall | ProposalRefused:
    people = filled[_PEOPLE]
    listed = people if isinstance(people, list) else [people]
    if not all(isinstance(each, str) and _ADDRESS.fullmatch(each) for each in listed):
        return ProposalRefused("to must be a list of email addresses.")
    if len(str(filled["subject"]).splitlines()) != 1:
        return ProposalRefused("subject must be one line.")
    arguments: JsonObject = {
        "to": listed,
        "subject": filled["subject"],
        "body": filled["text"],
    }
    return HandedCall("gmail", "send_email", arguments)


def _event(filled: JsonObject) -> HandedCall | ProposalRefused:
    times = _times(str(filled["start"]), str(filled["end"]))
    if isinstance(times, ProposalRefused):
        return times
    arguments: JsonObject = {"summary": filled["title"], **times}
    for name, argument in (("where", "location"), ("notes", "description")):
        if filled.get(name):
            arguments[argument] = filled[name]
    return HandedCall("calendar", "add_event", arguments)


def _times(start: str, end: str) -> JsonObject | ProposalRefused:
    try:
        if len(start) == len(end) == _DAY_CHARS:
            first, last = date.fromisoformat(start), date.fromisoformat(end)
            if last < first:
                return ProposalRefused("end is before start.")
            # The calendar wants the day after the last one.
            after = last + timedelta(days=1)
            return {
                "startTime": f"{first}T00:00:00",
                "endTime": f"{after}T00:00:00",
                "allDay": True,
            }
        begins, ends = datetime.fromisoformat(start), datetime.fromisoformat(end)
    except (ValueError, OverflowError):
        return ProposalRefused(_NO_TIME)
    # A time with a zone of its own would be another hour than the page shows.
    has_zone = begins.tzinfo is not None or ends.tzinfo is not None
    if has_zone or _DAY_CHARS in (len(start), len(end)):
        return ProposalRefused(_NO_TIME)
    if ends <= begins:
        return ProposalRefused("end must be after start.")
    return {
        "startTime": begins.isoformat(timespec="seconds"),
        "endTime": ends.isoformat(timespec="seconds"),
    }


def _notion_page(filled: JsonObject) -> HandedCall | ProposalRefused:
    if found := _TAGS.search(str(filled["text"])):
        return ProposalRefused(f"text can't hold Notion's own {found[1].lower()} tag.")
    page: JsonObject = {
        "properties": {"title": filled["title"]},
        "content": filled["text"],
    }
    return HandedCall("notion", "create_page", {"pages": [page]})


def _message(filled: JsonObject) -> HandedCall:
    arguments: JsonObject = {
        "channel_id": filled["channel"],
        "message": filled["text"],
    }
    return HandedCall("slack", "send_message", arguments)


_FORMS: Mapping[SendPlace, _Form] = {
    "gmail": _Form((_PEOPLE, "subject", "text"), (), _email),
    "calendar": _Form(("title", "start", "end"), ("where", "notes"), _event),
    "notion": _Form(("title", "text"), (), _notion_page),
    "slack": _Form(("channel", "text"), (), _message),
}
