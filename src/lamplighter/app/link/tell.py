"""Telling you something outside a chat: a notice saved, then shown on the Mac.

A notice is saved as a `notice_saved` event in the service's own session,
with an outbox row for the Mac, and a second row for the phone when the
notice needs you and the phone takes copies. All three are one
transaction, so a kill cannot leave a notice with its phone copy missing.
"""

import asyncio
import dataclasses
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Protocol

from lamplighter.core.deleted_session import service_session_started
from lamplighter.core.event_types import NOTICE_SAVED, READ_VERSION
from lamplighter.ports import (
    ActChange,
    ActStore,
    Clock,
    EventLog,
    Failure,
    IdSource,
    NewEvent,
    Outbound,
    ServiceEvents,
    notice_out_id,
    phone_copy_out_id,
    service_session_id,
    utc_text,
)
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_records import NoticeKind, Place

# How an episode of a lasting state ends: the stretch began, or it ended.
BEGAN = " began"
ENDED = " ended"


@dataclass(frozen=True)
class Told:
    """One notice to tell.

    `about` names what the notice is about by ids, such as a job or a
    connector, and never holds a session's words. `episode` names one
    stretch of a lasting state, such as the time its beginning was told
    joined with `began`. A state told again with the same episode is
    not saved twice. A notice of a thing that happened once has none.
    `on_phone` is what the phone's copy says in place of `text`, when that
    names something that stays on this Mac.
    """

    kind: NoticeKind
    text: str
    needs_you: bool
    about: Mapping[str, str] = field(default_factory=dict[str, str])
    episode: str | None = None
    on_phone: str | None = None


def notice_change(told: Told, notice_id: str, at: str, to_phone: bool) -> ActChange:
    """Give what saves a notice, as a part of an act's own change.

    `to_phone` says a copy goes to the phone too. The Mac's row is named
    after the notice, and the phone's after the Mac's.
    """
    out_id = notice_out_id(notice_id)
    payload: JsonObject = {
        "notice": notice_id,
        "notice_kind": told.kind,
        "text": told.text,
        "needs_you": told.needs_you,
        "out_id": out_id,
        "to_phone": to_phone,
        "episode": told.episode,
        "about": dict(told.about),
    }
    saved = NewEvent(NOTICE_SAVED, READ_VERSION[NOTICE_SAVED], payload, at)
    rows = [_row(out_id, told.text, "mac")]
    if to_phone:
        rows.append(
            _row(phone_copy_out_id(out_id), told.on_phone or told.text, "phone")
        )
    return ActChange(
        service=ServiceEvents(service_session_started(at), (saved,)),
        enqueue=tuple(rows),
    )


class Telling(Protocol):
    """Tells you something outside a chat, and a lasting state once a stretch."""

    async def tell(self, told: Told) -> Failure | None:
        """Tell the notice, unless its episode was told already."""
        ...

    async def began(self, told: Told) -> Failure | None:
        """Tell that the state began, unless its stretch was told already."""
        ...

    async def ended(self, told: Told) -> Failure | None:
        """Tell that the state ended, when its stretch was told to begin."""
        ...


@dataclass(frozen=True)
class TellParts:
    """What telling needs.

    `lock` is the act lock, since a notice writes the store as an act
    does. `copies` says a phone is paired and takes copies of the notices
    that need you. `saved` is called after each notice is saved, to wake
    the parts that show it.
    """

    acts: ActStore
    log: EventLog
    clock: Clock
    ids: IdSource
    lock: asyncio.Lock
    copies: Callable[[], bool]
    saved: Callable[[], None]


class Teller:
    """Saves each notice once, for a caller outside an act. Satisfies Telling."""

    def __init__(self, parts: TellParts) -> None:
        """Tell with these parts."""
        self._parts = parts

    async def tell(self, told: Told) -> Failure | None:
        """Save the notice and its rows, or nothing when its episode was told.

        It gives the store's failure. Nothing is shown before the notice is
        saved, so a notice whose save failed is not shown anywhere.
        """
        async with self._parts.lock:
            if told.episode is not None:
                newest = await self._newest(told)
                if isinstance(newest, Failure):
                    return newest
                if newest.episode == told.episode:
                    return None
            saved = await self._save(told, told.needs_you)
        return self._shown(saved)

    async def began(self, told: Told) -> Failure | None:
        """Tell that a lasting state began, once for its stretch.

        A stretch told to begin and not told to end goes on, such as one a
        restart cut through, so nothing is told. Otherwise the stretch
        begins now, and that time names its episode.
        """
        parts = self._parts
        async with parts.lock:
            newest = await self._newest(told)
            if isinstance(newest, Failure):
                return newest
            if _is_open(newest.episode):
                return None
            episode = utc_text(parts.clock.now()) + BEGAN
            began = dataclasses.replace(told, episode=episode)
            saved = await self._save(began, told.needs_you)
        return self._shown(saved)

    async def ended(self, told: Told) -> Failure | None:
        """Tell that a lasting state ended, when its stretch was told to begin.

        The end's episode is the stretch's own, so it is told once. It goes
        to the phone when its beginning did, even though it needs nothing
        of you: a beginning the phone shows late, after the end, would
        otherwise stand there uncorrected.
        """
        async with self._parts.lock:
            newest = await self._newest(told)
            if isinstance(newest, Failure):
                return newest
            if newest.episode is None or not _is_open(newest.episode):
                return None
            episode = newest.episode.removesuffix(BEGAN) + ENDED
            ended = dataclasses.replace(told, episode=episode)
            saved = await self._save(ended, newest.to_phone)
        return self._shown(saved)

    async def _save(self, told: Told, phone_copy: bool) -> int | Failure:
        # Called with the act lock held. `phone_copy` says the notice is one
        # for the phone, which gets it while it takes copies.
        parts = self._parts
        at = utc_text(parts.clock.now())
        to_phone = phone_copy and parts.copies()
        change = notice_change(told, parts.ids.new_id(), at, to_phone)
        return await parts.acts.save(None, change)

    def _shown(self, saved: int | Failure) -> Failure | None:
        # After the lock: the parts that show a notice look again.
        if isinstance(saved, Failure):
            return saved
        self._parts.saved()
        return None

    async def _newest(self, told: Told) -> "_Newest | Failure":
        # The newest notice of the same kind about the same things. The
        # service's session holds only notices and the notes of deleted
        # sessions, so it is read whole.
        events = await self._parts.log.read(service_session_id(), 0)
        if isinstance(events, Failure):
            return events
        about = dict(told.about)
        for event in reversed(events):
            payload = event.payload
            if event.type != NOTICE_SAVED or payload.get("notice_kind") != told.kind:
                continue
            if payload.get("about") != about:
                continue
            episode = payload.get("episode")
            return _Newest(
                episode if isinstance(episode, str) else None,
                payload.get("to_phone") is True,
            )
        return _Newest(None, False)


@dataclass(frozen=True)
class _Newest:
    # The newest notice of a kind and subject: its episode, and whether it
    # went to the phone.
    episode: str | None
    to_phone: bool


def _is_open(episode: str | None) -> bool:
    # A stretch told to begin and not yet told to end.
    return episode is not None and episode.endswith(BEGAN)


def _row(out_id: str, text: str, place: Place) -> Outbound:
    return Outbound(
        out_id=out_id,
        session_id=service_session_id(),
        kind="notice",
        text=text,
        place=place,
    )
