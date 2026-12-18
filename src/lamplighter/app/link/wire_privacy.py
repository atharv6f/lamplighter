"""The wire of privacy: the job ledger, and when the service was last alive."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from lamplighter.app.heartbeat_file import last_alive
from lamplighter.app.link.own_parts import WireSources
from lamplighter.ports import JobLedger


@dataclass(frozen=True)
class PrivacyParts:
    """What the privacy page reads beside the log, the outbox and your settings.

    `jobs` names the job, and its time to catch up, of a session that
    holds a call. `alive_now` says when the service was last alive, where
    the newest stretch of heartbeat pings ends: now while it runs, its last
    heartbeat while it is off, or None with none. Both processes have them,
    so the reader answers too.
    """

    jobs: JobLedger
    alive_now: Callable[[], datetime | None]


def wire_privacy(sources: WireSources) -> PrivacyParts:
    """Give the privacy parts, in the running service and in the reader alike."""
    if sources.service is None:
        return PrivacyParts(sources.stores.jobs, lambda: last_alive(sources.folder))
    return PrivacyParts(sources.stores.jobs, sources.clock.now)
