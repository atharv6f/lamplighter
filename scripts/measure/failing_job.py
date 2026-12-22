"""Runs a job whose check always fails, on a route of two models, until its repairs end.

    uv run python -m scripts.measure.failing_job

The service runs on folders of its own, without Telegram, with a job every
5 minutes that asks for a one-line file. Its check always exits 1 with a
line of evidence, so the job's run and both its repairs fail it. The
route starts on Claude Haiku 5.5 and has the frontier model above it.
Once the last reply waits, a chat attaches to the job's session, as you
would, so the reply reaches you and the row settles. It takes up to about
20 minutes and some ten model calls, most of them on the frontier model.
The job's next occurrence may start before the service is stopped; it is
stopped with the service, and is not judged.

Rule: three runs in the job's session, the first started by `job` and two
by `repair`. Each has one `check_verdict`, all of the check's one hash. One
reply reaches you, with three verdicts. The row is `failed`,
`check:<name>`. The first repair's `route_decided` has the reason
`check_failed` and names the model above the first attempt's. A first
attempt that already ended on the top model leaves no move to see, and
fails, with a line saying to run it again.

Then the job's session goes to a Phoenix of its own and is judged as
`trace_verdicts` judges a chat's: the job run of the verdict in Phoenix.
"""

import shutil
import tempfile
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

from lamplighter.core import REPLY_READY, ROUTE_DECIDED
from lamplighter.ports import RUN_STARTED, Event, OccurrenceRow, OutboxRow, out_id_for
from scripts.measure.job_ending import job_ended
from scripts.measure.own_checks import check_written, jobs_written
from scripts.measure.own_service import start_service, stop_service
from scripts.measure.own_settings import Own, own_settings, replaced_once
from scripts.measure.session_cost import spent
from scripts.measure.store_reading import outbox_rows, read_session
from scripts.measure.trace_verdicts import judge
from scripts.measure.verdict import judged

JOB = "failing-total"
CHECK = "always-fails"
SCRIPT = (
    "#!/bin/bash\n"
    "echo 'The made-up total is wrong: total.txt must hold the sum of no file.'\n"
    "exit 1\n"
)
JOBS = f"""[[jobs]]
id = "{JOB}"
every_minutes = 5
brief = "With write_file, write total.txt in the work folder with the one line: 13"
channel = "terminal"
check = "{CHECK}"
"""
# The route's one model becomes the second of two, with a cheaper one below.
ROUTE_LINE = ('models = ["frontier"]', 'models = ["small", "frontier"]')
TOP_PLACE = 1
# Claude Haiku 5.5, as the claude-api reference gives it on 3 December
# 2026: a 1M window, 128K of output, and $0.10 and $0.50 a million tokens
# in and out for a prompt of up to 100K tokens, which context.max_prompt_tokens
# keeps every prompt to. A cache read is 0.1 of the input price and a write
# 1.25 of it.
SMALL_MODEL = """
[[models]]
name = "small"
adapter = "anthropic"
model = "claude-haiku-5-5"
window = 1_000_000
max_output = 128_000
tool_calls = true
cache_hints = 4
count_error_permille = 50
concurrent_requests = 4
[models.prices]
input_uncached = 100_000
cache_read = 10_000
cache_write = 125_000
output = 500_000
"""
WANTED_TRIGGERS = ["job", "repair", "repair"]
# Each attempt's verdict as the one reply shows it: the report's two lines
# of the earlier attempts, then the footer of the last.
VERDICT_LINES = ("[First attempt: fail.", "[Repair 1: fail.", "[Failed its check,")


def two_model_settings(root: Path) -> Own:
    """Write own settings whose one route has the small model below the frontier."""
    own = own_settings(root)
    text = replaced_once(own.settings.read_text(), *ROUTE_LINE)
    own.settings.write_text(text + SMALL_MODEL)
    return own


def routes_of(events: Sequence[Event], run: Event) -> list[Event]:
    """Give the `route_decided` events of the run that `run` started, in order."""
    return [e for e in events if e.type == ROUTE_DECIDED and e.run_id == run.run_id]


def attempt_places(events: Sequence[Event]) -> list[int]:
    """Give the place the first attempt ended on, or nothing if it chose none."""
    starts = [e for e in events if e.type == RUN_STARTED]
    return [place(r) for r in routes_of(events, starts[0])[-1:]] if starts else []


def place(route: Event) -> int:
    """Give the place on its ladder that a `route_decided` names."""
    position = route.payload["position"]
    assert isinstance(position, int), route
    return position


def replies_sent(
    session: str, events: Sequence[Event], rows: Sequence[OutboxRow]
) -> list[str]:
    """Give the state of each outbox row made from a reply of the session."""
    replies = {out_id_for(session, e.seq) for e in events if e.type == REPLY_READY}
    return [row.state for row in rows if row.out_id in replies]


def judge_chain(
    events: Sequence[Event],
    row: OccurrenceRow,
    screen: str,
    sent: Sequence[str],
    wanted: str,
) -> tuple[str, bool]:
    """Say what the job's session shows, and whether it holds to the rule."""
    starts = [e for e in events if e.type == RUN_STARTED]
    triggers = [s.payload.get("trigger") for s in starts]
    verdicts = [e for e in events if e.type == "check_verdict"]
    per_run = Counter(e.run_id for e in verdicts)
    hashes = {str(e.payload.get("check_hash")) for e in verdicts}
    once = [per_run[s.run_id] for s in starts]
    shown = [line in screen for line in VERDICT_LINES]
    # The repair moves up from the model the first attempt ended on, which
    # a struggle in that attempt may already have moved.
    attempt = routes_of(events, starts[0])[-1:] if starts else []
    repair = routes_of(events, starts[1])[:1] if len(starts) > 1 else []
    routes = [*attempt, *repair]
    moved = [(r.payload["model"], r.payload["reason"]) for r in routes]
    up = len(routes) == 2 and (
        routes[1].payload["reason"] == "check_failed"
        and place(routes[1]) > place(routes[0])
    )
    saw = (
        f"triggers {triggers}; verdicts a run {once}, hashes {len(hashes)}"
        f" (the check's: {hashes == {wanted}}); replies in the outbox {sent}, verdicts"
        f" shown {shown}; row {row.state} {row.reason}; the attempt's last"
        f" model and the repair's first {moved}"
    )
    held = (
        triggers == WANTED_TRIGGERS
        and once == [1, 1, 1]
        and hashes == {wanted}
        and sent == ["sent"]
        and all(shown)
        and (row.state, row.reason) == ("failed", f"check:{CHECK}")
        and up
    )
    return saw, held


def main() -> int:
    """Run the failing job until its row settles, and judge its session."""
    root = Path(tempfile.mkdtemp())
    try:
        own = two_model_settings(root)
        wanted = check_written(own, CHECK, SCRIPT)
        jobs_written(own, JOBS)
        child = start_service(own)
        try:
            row, screen = job_ended(own, child, JOB)
        finally:
            print(f"The service stopped with {stop_service(child)}.")
        assert row.session_id is not None, row
        events = read_session(own.store, row.session_id)
        rows = outbox_rows(own.store, row.session_id)
        sent = replies_sent(row.session_id, events, rows)
        spent(own.store, row.session_id)
        saw, held = judge_chain(events, row, screen, sent, wanted)
        rule = (
            "runs started by job, repair, repair; one verdict each, of one hash;"
            " one reply with three verdicts; the row failed, check:<name>; the"
            " first repair moved up a model for check_failed"
        )
        if not held and TOP_PLACE in attempt_places(events):
            print("The first attempt ended on the top model: run it again.")
        failing = judged("A failing job", saw, rule, held)
        print("The job's session in Phoenix:")
        return max(failing, judge(events, root))
    finally:
        shutil.rmtree(root)


if __name__ == "__main__":
    raise SystemExit(main())
