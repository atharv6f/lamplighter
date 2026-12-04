"""Waits, with the service up, for a job's first occurrence to run, reply and settle."""

import subprocess

from lamplighter.core import REPLY_READY
from lamplighter.ports import END_STATES, OccurrenceRow
from scripts.measure.chat_session import waiting_reply
from scripts.measure.own_settings import Own
from scripts.measure.store_reading import job_rows, read_session
from scripts.measure.waiting import until

# An every-5-minutes job first comes due at the next five minutes after
# the service first reads it, and the service ticks every 15 seconds.
FIRST_S = 420.0
# A run and two repairs, each a few model calls and a check.
CHAIN_S = 900.0
# The row settles at the tick after the reply is sent.
SETTLE_S = 120.0


def first_claimed(
    own: Own, child: subprocess.Popen[bytes], job_id: str
) -> OccurrenceRow | None:
    """Give the job's first row that was run, or None while there is none yet.

    Stops the measurement, with the end of the service's log, if the
    service has ended.
    """
    alive(own, child)
    if not (own.store / "state.db").is_file():
        return None
    return next((row for row in job_rows(own.store, job_id) if row.session_id), None)


def alive(own: Own, child: subprocess.Popen[bytes]) -> None:
    """Stop the measurement, showing the end of the service's log, if it has ended."""
    code = child.poll()
    if code is None:
        return
    log = own.root / "logs" / "service.log"
    tail = log.read_text()[-4_000:] if log.is_file() else "(no log)"
    raise SystemExit(f"The service ended with {code}. The end of its log:\n{tail}")


def job_ended(
    own: Own, child: subprocess.Popen[bytes], job_id: str
) -> tuple[OccurrenceRow, str]:
    """Wait for the job's first run to end, take its reply, and wait for its row.

    The reply waits for a terminal, so a chat attaches to the session to
    take it, as you would. Gives the settled row and the chat's screen.
    """
    row = until(
        "the job's first run", FIRST_S, lambda: first_claimed(own, child, job_id)
    )
    session = row.session_id
    assert session is not None, row

    def reply_sent() -> bool | None:
        alive(own, child)
        events = read_session(own.store, session)
        # Held replies wait for a repair; the one that is not held is yours.
        sent = [e for e in events if e.type == REPLY_READY and not e.payload["held"]]
        return True if sent else None

    until("the reply that reaches you", CHAIN_S, reply_sent)
    screen = waiting_reply(own.settings, session)

    def settled() -> OccurrenceRow | None:
        alive(own, child)
        now = next(r for r in job_rows(own.store, job_id) if r.key == row.key)
        return now if now.state in END_STATES else None

    return until("the job's row to settle", SETTLE_S, settled), screen
