"""The wire of privacy: the job ledger, which names the job a held run belongs to."""

from dataclasses import dataclass

from lamplighter.app.link.own_parts import WireSources
from lamplighter.ports import JobLedger


@dataclass(frozen=True)
class PrivacyParts:
    """What the privacy page reads beside the log and your settings.

    `jobs` names the job, and its time to catch up, of a session that
    holds a call. Both processes have it, so the reader answers too.
    """

    jobs: JobLedger


def wire_privacy(sources: WireSources) -> PrivacyParts:
    """Give the privacy parts, in the running service and in the reader alike."""
    return PrivacyParts(jobs=sources.stores.jobs)
