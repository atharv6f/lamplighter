"""Needs you, for a chat: what waits for you, and putting one of it off."""

from collections.abc import Sequence
from datetime import datetime, time
from typing import cast
from zoneinfo import ZoneInfo

from lamplighter.app.link.attention import questions_now
from lamplighter.app.own_pages.page import (
    NO_REQUEST_YET,
    Asking,
    Change,
    Look,
    any_thing,
)
from lamplighter.app.owner import told_zone
from lamplighter.core import Thing
from lamplighter.ports import (
    Failure,
    LeftOut,
    LeftOutKind,
    PageChange,
    PageLink,
    PageStep,
    ThingKind,
    utc_text,
)
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    AttentionBringBackParams,
    AttentionEntry,
    AttentionListParams,
    AttentionListReturns,
    AttentionPutOffParams,
    MarkedText,
    Question,
)

PAGE = "needs_you"
SHOWN = "shown"
NOTHING_WAITS = "Nothing waits for the person now."
NOT_THERE = (
    "Nothing that needs the person has the id {id}. Look at needs_you for the ids."
)
NOT_A_TIME = "Write to as YYYY-MM-DD HH:MM, or YYYY-MM-DD for 9:00 AM that day."
PAST = "{to} is over. Give a time that is still to come."
# When a day is named and no time: the start of a working day.
_MORNING = time(9)


async def look(asking: Asking) -> Look | Refusal | Failure:
    """Give what waits for you, and what you put off, each with its id."""
    found = await _entries(asking)
    if not isinstance(found, tuple):
        return found
    lines: list[str] = []
    links: list[PageLink] = []
    left_out: list[LeftOut] = []
    outside = False
    for entry in found:
        about = await _about(asking, entry)
        if isinstance(about, Failure):
            return about
        if about is not None and about.kept_here and not asking.knows_kept:
            left_out.append(_kept(about))
            continue
        # A thing's title may hold words that came from outside, and so may what a
        # run said it needs, which a model wrote after it read a page or a mail.
        outside = outside or any(each.source != "harness" for each in _words(entry))
        outside = outside or (about is not None and about.outside)
        lines.append(_line(asking, entry, about))
        links.append(_row(entry, about))
    text = "\n".join(lines) if lines else NOTHING_WAITS
    return Look(text, tuple(links), tuple(left_out), outside)


async def put_off(
    asking: Asking, what: str, to: str | None
) -> Change | str | Refusal | Failure:
    """Put the entry `what` off until the time `to`, in your zone."""
    entry = await _entry(asking, what)
    if not isinstance(entry, AttentionEntry):
        return entry
    until = _moment(to or "", _zone(asking))
    if until is None:
        return NOT_A_TIME
    if until <= asking.acts.context.clock.now():
        return PAST.format(to=to)
    made = utc_text(until)
    name = await _name(asking, entry)
    if isinstance(name, Failure):
        return name
    was = entry.put_off_until
    return Change(
        call="attention.put_off",
        params=AttentionPutOffParams(
            entry=entry.id, until=made, request_id=NO_REQUEST_YET
        ),
        shown=PageChange(
            line=f"{name} is back on {_when(until, _zone(asking))}.",
            page=PAGE,
            was=f"{name} is in Needs you now.",
        ),
        step=PageStep("put_off", entry.id, to),
        now=was or SHOWN,
        made=made,
        back=PageStep("show_again", entry.id)
        if was is None
        else PageStep("put_off", entry.id, _local(was, _zone(asking))),
        asks_after_outside=False,
    )


async def asked_already(asking: Asking, shown: PageChange) -> PageLink | None | Failure:
    """Give the other chat where this very change waits for your yes, if one does."""
    questions = await questions_now(asking.acts.context)
    if isinstance(questions, Failure):
        return questions
    for question in questions:
        if question.session == asking.chat or not _asks_for(question, shown):
            continue
        chat = await any_thing(asking, "chat", question.session)
        if isinstance(chat, Failure):
            return chat
        if chat is not None and (asking.knows_kept or not chat.kept_here):
            return PageLink(
                "chat", chat.title, chat.name.id, shown.line, note_outside=False
            )
    return None


def _asks_for(question: Question, shown: PageChange) -> bool:
    own = question.own_change
    return own is not None and shown == PageChange(
        own.line.text, own.page, own.was, own.id
    )


async def show_again(
    asking: Asking, what: str, to: str | None
) -> Change | str | Refusal | Failure:
    """Have an entry you put off wait for you again now. Only an undo does this."""
    del to
    entry = await _entry(asking, what)
    if not isinstance(entry, AttentionEntry):
        return entry
    name = await _name(asking, entry)
    if isinstance(name, Failure):
        return name
    return Change(
        call="attention.bring_back",
        params=AttentionBringBackParams(entry=entry.id, request_id=NO_REQUEST_YET),
        shown=PageChange(line=f"{name} is in Needs you now.", page=PAGE),
        step=PageStep("show_again", entry.id),
        now=entry.put_off_until or SHOWN,
        made=SHOWN,
        back=None,
        asks_after_outside=False,
    )


async def _entries(asking: Asking) -> tuple[AttentionEntry, ...] | Refusal | Failure:
    found = await asking.acts.read(
        "attention.list", AttentionListParams(), AttentionListReturns
    )
    if not isinstance(found, AttentionListReturns):
        return found
    # The chat that asks is at work, so what it waits for itself is no news.
    return tuple(each for each in found.entries if each.session != asking.chat)


async def _entry(
    asking: Asking, entry_id: str
) -> AttentionEntry | str | Refusal | Failure:
    found = await _entries(asking)
    if not isinstance(found, tuple):
        return found
    entry = next((each for each in found if each.id == entry_id), None)
    if entry is None:
        return NOT_THERE.format(id=entry_id)
    about = await _about(asking, entry)
    if isinstance(about, Failure):
        return about
    if about is not None and about.kept_here and not asking.knows_kept:
        return NOT_THERE.format(id=entry_id)
    return entry


async def _about(asking: Asking, entry: AttentionEntry) -> Thing | None | Failure:
    # The saved thing an entry is about, whose mark says who may know of it. A chat
    # goes before its job, since a run of a job may be kept where its job isn't.
    ids: Sequence[tuple[ThingKind, str | None]] = (
        ("chat", entry.session),
        ("job", entry.job),
        ("fact", entry.memory),
    )
    for kind, thing_id in ids:
        if thing_id is not None:
            found = await any_thing(asking, kind, thing_id)
            if found is not None:
                return found
    return None


async def _name(asking: Asking, entry: AttentionEntry) -> str | Failure:
    about = await _about(asking, entry)
    if isinstance(about, Failure):
        return about
    return _first_line(entry) if about is None or not about.title else about.title


def _kept(thing: Thing) -> LeftOut:
    return LeftOut(cast(LeftOutKind, thing.name.kind), thing.name.id, thing.title)


def _words(entry: AttentionEntry) -> list[MarkedText]:
    # What the entry is about, what you must do, and what goes wrong if you don't.
    said = (entry.line, entry.said, entry.otherwise)
    return [each for each in said if each is not None]


def _line(asking: Asking, entry: AttentionEntry, about: Thing | None) -> str:
    zone = _zone(asking)
    said = "\n".join(each.text for each in _words(entry)).splitlines()
    # The harness puts this in a call by itself. The chat is named at the end.
    said = [line for line in said if not line.lstrip().startswith("from_chat: ")]
    parts = [f"{entry.id}: {' '.join(' '.join(said).split())}"]
    if about is not None and about.title:
        parts.append(f"In {about.name.kind} {about.title!r} ({about.name.id}).")
    if entry.due is not None:
        parts.append(f"Closes {_local(entry.due, zone)}.")
    if entry.put_off_until is not None:
        parts.append(f"Put off until {_local(entry.put_off_until, zone)}.")
    return " ".join(parts)


def _first_line(entry: AttentionEntry) -> str:
    # It names the entry. The arguments of a call that asks stand under it.
    return entry.line.text.partition("\n")[0]


def _row(entry: AttentionEntry, about: Thing | None) -> PageLink:
    line = _first_line(entry)
    if about is None or not about.title:
        return PageLink(PAGE, line)
    return PageLink(
        about.name.kind,
        about.title,
        about.name.id,
        line,
        note_outside=entry.line.source == "outside",
    )


def _zone(asking: Asking) -> ZoneInfo:
    return told_zone(asking.acts.context.settings.held.get())


def _moment(text: str, zone: ZoneInfo) -> datetime | None:
    try:
        found = datetime.fromisoformat(text.strip())
    except ValueError:
        return None
    if len(text.strip()) <= len("2026-12-29"):
        found = datetime.combine(found.date(), _MORNING)
    return found if found.tzinfo is not None else found.replace(tzinfo=zone)


def _local(saved: str, zone: ZoneInfo) -> str:
    return f"{datetime.fromisoformat(saved).astimezone(zone):%Y-%m-%d %H:%M}"


def _when(moment: datetime, zone: ZoneInfo) -> str:
    return f"{moment.astimezone(zone):%A, %B %-d at %-I:%M %p}"
