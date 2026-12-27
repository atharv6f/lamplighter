"""The rows of one job's occurrences: what every row of the job shares, and each row.

A tick writes its rows from these, and so does a run you start by hand,
so both carry the job and the hashes of its check the same way.
"""

import dataclasses
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from lamplighter.core.schedule import occurrence_key
from lamplighter.ports import (
    CHECKED_ROW_VERSION,
    CLAIMS,
    MISSING_CHECK,
    ArrivedMail,
    OccurrenceMode,
    OccurrenceRow,
    ScheduledJob,
    job_hash,
    job_json,
    job_session_id,
    rehearsal_session_id,
    utc_text,
)

# Ends the key of a run you started by hand. Every scheduled key is the
# job's id and an instant, and none ends so, so the two never meet.
BY_HAND_KEY_END = "#by_hand"
# Ends the key of a run that new email started, for the same reason.
MAIL_KEY_END = "#mail"
# Ends the key of a rehearsal you asked for, which has no ledger row.
REHEARSAL_KEY_END = "#rehearsal"


@dataclass(frozen=True, slots=True)
class OccurrenceFacts:
    """What every row of one job written at one moment shares.

    `now` is that moment, in the saved time form. `check_hash` and
    `wake_hash` are the hashes of the job's check and wake test files then.
    """

    job: ScheduledJob
    job_json: str
    job_hash: str
    now: str
    check_hash: str | None
    wake_hash: str | None

    def skipped(self, instant: datetime, reason: str) -> OccurrenceRow:
        """Give the row of a due time that is not run, and why."""
        return self._row(instant, reason=reason, claimed=None)

    def claimed(self, instant: datetime, mode: OccurrenceMode) -> OccurrenceRow:
        """Give the row of a due time whose run starts now, `running`."""
        return self._row(instant, reason=None, claimed=mode)

    def mailed(self, instant: datetime, mail: tuple[ArrivedMail, ...]) -> OccurrenceRow:
        """Give the row of a run that new email starts now, at `instant`."""
        row = self.claimed(instant, "on_time")
        key = row.key + MAIL_KEY_END
        return dataclasses.replace(
            row, key=key, session_id=job_session_id(key), mail=mail
        )

    def rehearsed(self, instant: datetime) -> OccurrenceRow:
        """Give the row a rehearsal you asked for at `instant` is built from.

        It is a run by hand's row with a key and a session of its own. It is
        never saved: the ledger holds runs of the job, and a rehearsal is
        not one.
        """
        row = self.claimed(instant, "by_hand")
        key = row.key.removesuffix(BY_HAND_KEY_END) + REHEARSAL_KEY_END
        return dataclasses.replace(row, key=key, session_id=rehearsal_session_id(key))

    def _row(
        self, instant: datetime, reason: str | None, claimed: OccurrenceMode | None
    ) -> OccurrenceRow:
        key = occurrence_key(self.job.id, instant)
        if claimed == "by_hand":
            key += BY_HAND_KEY_END
        return OccurrenceRow(
            key=key,
            job_id=self.job.id,
            due_at=utc_text(instant),
            state="skipped" if claimed is None else "running",
            reason=reason,
            mode=claimed,
            session_id=None if claimed is None else job_session_id(key),
            deliver_to=self.job.channel,
            job_hash=self.job_hash,
            job_json=self.job_json,
            claimed_at=self.now,
            ended_at=self.now if claimed is None else None,
            v=CHECKED_ROW_VERSION,
            # Only a claim runs the check, so only a claim keeps its hashes.
            check_hash=None if claimed is None else self.check_hash,
            wake_hash=None if claimed is None else self.wake_hash,
        )


def facts_of(
    job: ScheduledJob,
    check_hashes: Mapping[str, str | None],
    now: datetime,
) -> OccurrenceFacts:
    """Give what every row of `job` written at `now` shares.

    `check_hashes` holds the hash of each check and wake test file the job
    names, or None for a file that is not there.
    """
    text = job_json(job)
    check = None if job.check == CLAIMS else _hash_of(job.check, check_hashes)
    wake = None if job.wake_test is None else _hash_of(job.wake_test, check_hashes)
    return OccurrenceFacts(job, text, job_hash(text), utc_text(now), check, wake)


def _hash_of(name: str, check_hashes: Mapping[str, str | None]) -> str:
    # The caller reads every name a job gives, so a name that is
    # not in the map is a bug.
    found = check_hashes[name]
    return MISSING_CHECK if found is None else found


def is_rehearsal_key(key: str) -> bool:
    """Say whether the key is a rehearsal's you asked for."""
    return key.endswith(REHEARSAL_KEY_END)
