"""The port for the run ledger: one row for every occurrence of every job."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

from lamplighter.ports.failure import Failure
from lamplighter.ports.mailbox import (
    ArrivedMail,
    MailMark,
    SavedMailMark,
    is_arrived,
    is_mail_account,
)
from lamplighter.ports.scheduled_job import DeliverTo
from lamplighter.ports.value_rules import is_hash, is_id, is_time_text

type OccurrenceState = Literal[
    "running",
    "waiting",
    "ok",
    "failed",
    "delivery_failed",
    "refused",
    "skipped",
    "expired",
]
# `by_hand` is a run you started yourself, at the moment you asked.
type OccurrenceMode = Literal["on_time", "catch_up", "by_hand"]

UNSETTLED: tuple[OccurrenceState, ...] = ("running", "waiting")
END_STATES: tuple[OccurrenceState, ...] = (
    "ok",
    "failed",
    "delivery_failed",
    "refused",
    "skipped",
    "expired",
)
# `you` is a due time you asked to skip.
SKIP_REASONS = ("collapsed", "overlap", "too_late", "you")
# The reason of a claimed row skipped by its wake test.
NOTHING_NEW = "nothing_new"
# The hash a row gives a check or a wake test whose file was not there at
# its claim.
MISSING_CHECK = "missing"
# The version of a row that holds its check's hashes.
CHECKED_ROW_VERSION = 2
# The reason of a row refused because an account needs a new sign-in. One
# that waits for the sign-in has the account's name after a colon.
SIGN_IN_NEEDED = "sign_in_needed"
# The end states a settled row may move to. `skipped` is written only by a
# tick, with its row.
SETTLED_STATES: tuple[OccurrenceState, ...] = (
    "ok",
    "failed",
    "delivery_failed",
    "refused",
    "expired",
)


@dataclass(frozen=True, slots=True)
class JobSkip:
    """A due time of a job that you asked to skip, before it came."""

    job_id: str
    due_at: str


@dataclass(frozen=True, slots=True)
class RowsQuery:
    """Which rows a page of the ledger holds, newest first.

    Each filter left None takes every row: `job_id` keeps one job's rows,
    `states` the rows in those states, and `start` and `end` the rows due
    at or after `start` and before `end`. `older_than` is the place of the
    last row of the page before, its `due_at` and its key: the page holds
    only rows after it in the order. `but_looks` leaves out the looks of your
    checks, which you are shown nowhere. At most `limit` rows are given.
    """

    job_id: str | None = None
    states: tuple[OccurrenceState, ...] | None = None
    start: str | None = None
    end: str | None = None
    older_than: tuple[str, str] | None = None
    but_looks: bool = False
    limit: int = 200


@dataclass(frozen=True, slots=True)
class OccurrenceRow:
    """One occurrence of a job and how it went.

    `key` is the job's id and the instant, `due_at` the instant in the saved
    time form. A claimed row has its `mode` and `session_id`. A row written
    `skipped` has neither, and its `ended_at` is its `claimed_at`. `reason`
    says why a row was skipped, refused or failed, or that a waiting one
    waits for a new sign-in and not for an answer. `job_json` is the job as
    it was when the row was written, and `job_hash` its hash, so every run
    of the occurrence is built from the same job. From version 2, a claimed
    row has `check_hash` and `wake_hash`: the SHA-256 of the job's check
    file and of its wake test's at the claim, `missing` for a file that
    was not there, and None for the claim check or a job with no wake
    test. A version 1 row has both None. `on_this_mac` says the run of a
    row by hand is to use only the model on this Mac; any other row, and
    a row saved before it existed, has it False. `mail` is the new email
    that started the run, or the run a row by hand carries on, each account
    once, and empty for any other row.
    """

    key: str
    job_id: str
    due_at: str
    state: OccurrenceState
    reason: str | None
    mode: OccurrenceMode | None
    session_id: str | None
    deliver_to: DeliverTo
    job_hash: str
    job_json: str
    claimed_at: str
    ended_at: str | None
    v: int = 1
    check_hash: str | None = None
    wake_hash: str | None = None
    on_this_mac: bool = False
    mail: tuple[ArrivedMail, ...] = ()


def sign_in_wait_reason(server: str) -> str:
    """Give the reason of a row that waits for you to sign in to `server` again."""
    return f"{SIGN_IN_NEEDED}:{server}"


def awaited_account(row: OccurrenceRow) -> str | None:
    """Give the account whose sign-in a row waits for, or None for any other row."""
    reason, _, server = (row.reason or "").partition(":")
    waits = row.state == "waiting" and reason == SIGN_IN_NEEDED
    return server if waits else None


class JobLedger(Protocol):
    """Every occurrence of every job, and each job's horizon.

    A job's horizon is the latest wall time the scheduler has looked at for
    it, in the saved time form. A job that new email starts has a mark in each
    account too, up to where its mail was looked at. Callers can rely on this:

    - `record_tick` writes all its rows, its horizons, its removals and its
      marks in one transaction, forced to the drive before it returns. A kill
      leaves all of it or none of it, so mail is never marked as looked at
      without the row of the run that it started.
    - A key is written at most once. A row whose key is already saved, or
      is given twice in one call, makes the whole call a `conflict`, and
      nothing of it is written.
    - A tick writes a row only as `running`, claimed with its mode and
      session, or as `skipped`, with one of its four reasons. Any other
      row is `invalid_input`, and nothing of the call is written.
    - A move to the state the row already has changes nothing and succeeds,
      an end state included, so two callers that settle the same row do
      not clash. A waiting row alone may take another reason that way,
      since what it waits for can change while it waits. A row back in
      `running` has no reason. `running` and `waiting` move to each other and to every
      end state but `skipped`. `running` moves to `skipped` only with the
      reason `nothing_new`, when its wake test found nothing new. Any
      other move, out of an end state or of a key that is not saved, is
      `invalid_input`.
    - `unsettled` gives every row in `running` or `waiting`, oldest
      `due_at` first, then by key.
    - `rows` gives the rows with `due_at` at or after `since`, newest first,
      then by key, at most `limit` of them.
    - `due_between` gives every row with `due_at` at or after `start` and
      before `end`, oldest first, then by key.
    - `ended_between` gives every row with `ended_at` at or after `start`
      and before `end`, in the order they ended, then by key. A row not
      ended is never in it.
    - `page` gives the rows that `query` keeps, newest `due_at` first, then
      the greatest key first, and only those after `query.older_than` in
      that order. No row is on two pages, since each page starts strictly
      after the last row of the one before.
    - `count` gives how many rows the ledger holds. A row is never removed.
    - `newest_due` gives the newest `due_at` of each job id the ledger has
      ever held a row for.
    - `of_session` gives the claimed row whose session is the one named, in
      its state now, or None when no row names that session.
    - `newest_ok` gives the job's row in `ok` with the newest `due_at`, or
      None when the job has none. A job has one row for each due time.
    - `skips` gives every due time you asked to skip, by job id, then due
      time. Skips are saved with the act that asks for them, not through
      this port.
    - An expected failure is returned, never raised.
    """

    async def horizons(self) -> Mapping[str, str] | Failure:
        """Give each job's horizon, by job id."""
        ...

    async def newest_due(self) -> Mapping[str, str] | Failure:
        """Give the newest `due_at` of each job id that has a row."""
        ...

    async def record_tick(
        self,
        rows: Sequence[OccurrenceRow],
        horizons: Mapping[str, str],
        removed: Sequence[str],
        marks: Sequence[SavedMailMark] = (),
    ) -> None | Failure:
        """Write one tick's rows, horizons and marks, and remove the horizons named."""
        ...

    async def mail_marks(self) -> Mapping[tuple[str, str], MailMark] | Failure:
        """Give each job's mark in each account, by job id and account."""
        ...

    async def unsettled(self) -> tuple[OccurrenceRow, ...] | Failure:
        """Give every row that is `running` or `waiting`, oldest first."""
        ...

    async def move(
        self, key: str, state: OccurrenceState, reason: str | None, at: str
    ) -> None | Failure:
        """Move a row to a new state, with its reason, and the time of an end state."""
        ...

    async def rows(self, since: str, limit: int) -> tuple[OccurrenceRow, ...] | Failure:
        """Give the rows due at or after `since`, newest first."""
        ...

    async def page(self, query: RowsQuery) -> tuple[OccurrenceRow, ...] | Failure:
        """Give one page of the rows the query keeps, newest first."""
        ...

    async def count(self) -> int | Failure:
        """Give how many rows the ledger holds."""
        ...

    async def due_between(
        self, start: str, end: str
    ) -> tuple[OccurrenceRow, ...] | Failure:
        """Give every row due at or after `start` and before `end`, oldest first."""
        ...

    async def ended_between(
        self, start: str, end: str
    ) -> tuple[OccurrenceRow, ...] | Failure:
        """Give every row that ended at or after `start` and before `end`, in order."""
        ...

    async def of_session(self, session_id: str) -> OccurrenceRow | None | Failure:
        """Give the row whose run is that session, or None for any other session."""
        ...

    async def newest_ok(self, job_id: str) -> OccurrenceRow | None | Failure:
        """Give the job's newest row that ended `ok`, or None when none did."""
        ...

    async def skips(self) -> tuple[JobSkip, ...] | Failure:
        """Give every due time you asked to skip, by job id, then due time."""
        ...


def check_tick_rows(
    rows: Sequence[OccurrenceRow],
    horizons: Mapping[str, str],
    marks: Sequence[SavedMailMark],
    source: str,
) -> Failure | None:
    """Give `invalid_input` when what a tick writes breaks the port's rules.

    A key given twice in the rows is the caller's mistake too, and is a
    `conflict` as a key already saved is.
    """
    keys = [row.key for row in rows]
    if len(set(keys)) != len(keys):
        return Failure(
            kind="conflict",
            effect="none",
            message="One tick holds two rows with the same key.",
            source=source,
        )
    for row in rows:
        wrong = _wrong_tick_row(row)
        if wrong is not None:
            return _invalid(f"The row {row.key!r} {wrong}.", source)
    for job_id, at in horizons.items():
        if not job_id or not is_time_text(at):
            return _invalid(f"The horizon of {job_id!r} is not a saved time.", source)
    if not all(map(_is_saved_mark, marks)):
        return _invalid("A mark is not of a job's mail account at a time.", source)
    return None


def _is_saved_mark(saved: SavedMailMark) -> bool:
    timed = saved.mark is None or is_time_text(saved.mark.at)
    return bool(saved.job_id) and is_mail_account(saved.account) and timed


def check_move(
    before: OccurrenceState | None,
    after: OccurrenceState,
    reason: str | None,
    at: str,
    source: str,
) -> Failure | None:
    """Give `invalid_input` for a move the states forbid. None for one they allow.

    `before` is None for a key that is not saved. A move to the state the
    row has is allowed.
    """
    if before is None:
        return _invalid("No row has this key.", source)
    if not is_time_text(at):
        return _invalid("The time of a move must be a saved time.", source)
    if before == after:
        return None
    if before in UNSETTLED and (after in UNSETTLED or after in SETTLED_STATES):
        return None
    if (before, after, reason) == ("running", "skipped", NOTHING_NEW):
        return None
    return _invalid(f"A row cannot move from {before} to {after}.", source)


def _wrong_tick_row(row: OccurrenceRow) -> str | None:
    fields = _wrong_fields(row)
    if fields is not None:
        return fields
    if row.state == "running":
        claimed = row.mode is not None and row.session_id is not None
        if not claimed or row.reason is not None or row.ended_at is not None:
            return "is claimed without its mode and session, or with an end"
        return None
    if row.state == "skipped":
        bare = row.mode is None and row.session_id is None
        if not bare or row.reason not in SKIP_REASONS or row.ended_at != row.claimed_at:
            return "is skipped without its reason, or with a mode or session"
        return None
    return f"is written by a tick as {row.state}"


def _wrong_fields(row: OccurrenceRow) -> str | None:
    if not row.job_id or not row.key.startswith(f"{row.job_id}@"):
        return "has a key that does not start with its job id"
    if not is_time_text(row.due_at) or not is_time_text(row.claimed_at):
        return "has a time that is not a saved time"
    if not is_hash(row.job_hash):
        return "has a hash that is not 64 hex characters"
    if row.session_id is not None and not is_id(row.session_id):
        return "has a session id that breaks the id rule"
    if row.mail and (row.mode is None or not _is_mail_of_a_run(row.mail)):
        return "holds new email that can't have started a run"
    hashes = (row.check_hash, row.wake_hash)
    if row.v < CHECKED_ROW_VERSION and hashes != (None, None):
        return "holds a check's hash at a version before them"
    for found in hashes:
        if found is not None and found != MISSING_CHECK and not is_hash(found):
            return "has a check's hash that is not 64 hex characters or missing"
    return None


def _is_mail_of_a_run(mail: tuple[ArrivedMail, ...]) -> bool:
    accounts = {each.account for each in mail}
    return len(accounts) == len(mail) and all(map(is_arrived, mail))


def _invalid(message: str, source: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=source)
