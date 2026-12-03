"""Runs two jobs whose wake tests find nothing new, three times each.

    uv run python -m scripts.measure.wake_tests

The service runs on folders of its own, without Telegram, with two jobs
every 5 minutes. One wakes on a change of https://example.com/, a page
that does not change. The other has a wake test that always exits 1. The
page job's first run has no page to compare with, so it runs; a chat
attaches to its session to take the reply, as you would, so the row ends
`ok` and its page is the one later runs compare with. That must happen
before the next occurrence 5 minutes on, or it has no page to compare
with and runs; a first run takes well under a minute. It takes about 15
minutes and one or two calls of the frontier model.

Rule: the page job's first row is `ok`, and its next two are `skipped`,
`nothing_new`, with no `run_started` and no `model_request` in their
sessions. Each of the script job's three rows is `skipped`, `nothing_new`,
with neither too.
"""

import shutil
import tempfile
from collections.abc import Sequence
from pathlib import Path

from lamplighter.core import MODEL_REQUEST
from lamplighter.ports import END_STATES, NOTHING_NEW, RUN_STARTED, OccurrenceRow
from scripts.measure.job_ending import alive, job_ended
from scripts.measure.own_checks import check_written, jobs_written
from scripts.measure.own_service import start_service, stop_service
from scripts.measure.own_settings import Own, own_settings
from scripts.measure.session_cost import spent
from scripts.measure.store_reading import job_rows, read_session
from scripts.measure.verdict import judged
from scripts.measure.waiting import until

PAGE_JOB = "page-watch"
SCRIPT_JOB = "feed-watch"
WAKE_TEST = "never-new"
SCRIPT = "#!/bin/bash\necho 'Nothing new in the made-up feed.'\nexit 1\n"
JOBS = f"""[[jobs]]
id = "{PAGE_JOB}"
every_minutes = 5
brief = "Say in one line that the made-up page was looked at. Use no tool."
channel = "terminal"
wake_on_change = ["https://example.com/"]

[[jobs]]
id = "{SCRIPT_JOB}"
every_minutes = 5
brief = "Say in one line that the made-up feed has news. Use no tool."
channel = "terminal"
wake_test = "{WAKE_TEST}"
"""
TIMES = 3
SKIPPED = ("skipped", NOTHING_NEW)
PAGE_WANTED = [("ok", "None", MODEL_REQUEST, RUN_STARTED), SKIPPED, SKIPPED]
SCRIPT_WANTED = [SKIPPED] * TIMES
# After the page job's first row, two more occurrences 5 minutes apart.
REST_S = 900.0


def ended(own: Own, job_id: str) -> list[OccurrenceRow] | None:
    """Give the job's first `TIMES` rows that were run, once each has ended."""
    claimed = [row for row in job_rows(own.store, job_id) if row.session_id]
    if len(claimed) < TIMES or any(r.state not in END_STATES for r in claimed[:TIMES]):
        return None
    return claimed[:TIMES]


def described(own: Own, rows: Sequence[OccurrenceRow]) -> list[tuple[str, ...]]:
    """Give each row's state and reason, and the run events its session holds."""
    shown: list[tuple[str, ...]] = []
    for row in rows:
        assert row.session_id is not None, row
        types = {e.type for e in read_session(own.store, row.session_id)}
        runs = sorted(types & {RUN_STARTED, MODEL_REQUEST})
        shown.append((row.state, str(row.reason), *runs))
    return shown


def main() -> int:
    """Run both jobs three times each, and judge their rows."""
    root = Path(tempfile.mkdtemp())
    try:
        own = own_settings(root)
        check_written(own, WAKE_TEST, SCRIPT)
        jobs_written(own, JOBS)
        child = start_service(own)
        try:
            first, _ = job_ended(own, child, PAGE_JOB)

            def both() -> tuple[list[OccurrenceRow], list[OccurrenceRow]] | None:
                alive(own, child)
                page, script = ended(own, PAGE_JOB), ended(own, SCRIPT_JOB)
                return None if page is None or script is None else (page, script)

            page, script = until("three rows of each job", REST_S, both)
        finally:
            print(f"The service stopped with {stop_service(child)}.")
        assert first.session_id is not None, first
        spent(own.store, first.session_id)
        page_seen, script_seen = described(own, page), described(own, script)
        saw = f"page job {page_seen}; script job {script_seen}"
        rule = (
            "page job ok, then skipped nothing_new twice; script job skipped"
            " nothing_new three times; no run_started or model_request in a"
            " skipped one"
        )
        held = page_seen == PAGE_WANTED and script_seen == SCRIPT_WANTED
        return judged("Wake tests", saw, rule, held)
    finally:
        shutil.rmtree(root)


if __name__ == "__main__":
    raise SystemExit(main())
