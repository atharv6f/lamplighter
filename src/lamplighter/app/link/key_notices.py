"""The notices that a key was enrolled or dropped, and the start that tells any owed.

Each notice names its key by id and has the key's time of enrolment as
its episode, so a key enrolled twice is told twice and the same
enrolment is never told twice. A notice of a key dropped that was never
enrolled, but sat in the anchor, has no episode.

An act saves its notices in the same transaction as its request, after
the key file is written. A kill between the two leaves the file ahead of
the notices, so each start compares them and tells what is owed, before
it drops the keys that left the anchor.
"""

import logging
from collections.abc import Callable, Mapping, Sequence

from lamplighter.app.link.tell import Telling, Told, notice_change
from lamplighter.app.signing_keys import KeysRead, SigningKeys
from lamplighter.core.deleted_session import service_session_started
from lamplighter.core.event_types import NOTICE_SAVED
from lamplighter.ports import (
    ActChange,
    EnrolledKey,
    Event,
    EventLog,
    Failure,
    ServiceEvents,
    service_session_id,
)

ENROLLED_TEXT = (
    "A key was set up for the stronger confirmation."
    " A strong yes now takes its signature."
)
REMOVED_TEXT = (
    "A key was taken out of the stronger confirmation, as it left the anchor."
)
_KINDS = ("key_enrolled", "key_removed")
_log = logging.getLogger(__name__)


def enrolled_told(key: EnrolledKey) -> Told:
    """Give the notice that this key was enrolled."""
    return Told(
        kind="key_enrolled",
        text=ENROLLED_TEXT,
        needs_you=False,
        about={"key": key.id},
        episode=key.enrolled_at,
    )


def removed_told(key_id: str, enrolled_at: str | None) -> Told:
    """Give the notice that this key was dropped: with its enrolment, if it had one."""
    return Told(
        kind="key_removed",
        text=REMOVED_TEXT,
        needs_you=False,
        about={"key": key_id},
        episode=enrolled_at,
    )


def notices_change(
    told: Sequence[Told], new_id: Callable[[], str], at: str
) -> ActChange:
    """Give what saves these notices, as one act's change, none to the phone."""
    changes = [notice_change(each, new_id(), at, False) for each in told]
    events = tuple(
        event
        for change in changes
        if change.service is not None
        for event in change.service.events
    )
    if not events:
        return ActChange()
    rows = tuple(row for change in changes for row in change.enqueue)
    return ActChange(
        service=ServiceEvents(service_session_started(at), events), enqueue=rows
    )


async def keys_settled(
    signing: SigningKeys, teller: Telling, log: EventLog
) -> Failure | None:
    """Take the keys at the service's start, tell what is owed, then drop what left.

    A key file that cannot be read is logged and taken as no key at all:
    while the anchor holds a key no signature is taken, and nothing is
    told or dropped until it reads again. An anchor that cannot be
    checked takes a signature alone from no key, and tells and drops
    nothing either. A failure to save a notice is
    the store's, and is given back.
    """
    read = await signing.look()
    for problem in read.problems:
        _log.warning("The key anchor did not take a file: %s", problem)
    if isinstance(read.kept, Failure) or not read.checked:
        if isinstance(read.kept, Failure):
            _log.warning("Your signing keys could not be read: %s", read.kept.message)
        signing.take(read, ())
        return None
    signing.take(read, read.enrolled)
    events = await log.read(service_session_id(), 0)
    if isinstance(events, Failure):
        return events
    for told in owed(read, newest_key_notices(events)):
        failed = await teller.tell(told)
        if failed is not None:
            return failed
    if read.gone:
        # The anchor decides, so a key file that still names a key gone
        # from it changes nothing taken; the next start drops it again.
        failed = await signing.keep(read, read.enrolled)
        if failed is not None:
            _log.warning("Your key file could not be written: %s", failed.message)
    return None


def owed(read: KeysRead, newest: Mapping[str, tuple[str, str | None]]) -> list[Told]:
    """Give the notices a look owes, from the newest key notice told of each key.

    A key told enrolled and not enrolled now, with that enrolment, is
    told dropped. A key enrolled now and not told so is told enrolled.
    """
    enrolled = {(key.id, key.enrolled_at) for key in read.enrolled}
    told: list[Told] = []
    for key_id, (kind, episode) in newest.items():
        if kind == "key_enrolled" and (key_id, episode) not in enrolled:
            told.append(removed_told(key_id, episode))
    for key in read.enrolled:
        if newest.get(key.id) != ("key_enrolled", key.enrolled_at):
            told.append(enrolled_told(key))
    return told


def newest_key_notices(events: Sequence[Event]) -> dict[str, tuple[str, str | None]]:
    """Give the kind and episode of the newest key notice of each key, by its id."""
    newest: dict[str, tuple[str, str | None]] = {}
    for event in events:
        payload = event.payload
        kind = payload.get("notice_kind")
        if event.type != NOTICE_SAVED or kind not in _KINDS:
            continue
        about, episode = payload.get("about"), payload.get("episode")
        key_id = about.get("key") if isinstance(about, dict) else None
        if isinstance(key_id, str):
            newest[key_id] = (kind, episode if isinstance(episode, str) else None)
    return newest
