"""The reads of `reruns`: two runs compared, and where a check began to fail."""

import asyncio
import dataclasses
from pathlib import Path

from lamplighter.adapters.in_memory import InMemoryJobLedger, InMemoryMemoryStore
from lamplighter.app.config_record import read_draft
from lamplighter.app.link import LinkContext
from lamplighter.app.link.own_parts import OwnParts
from lamplighter.app.link.reruns import (
    NOT_STORED,
    record_compare,
    record_first_failure,
)
from lamplighter.app.link.wire_developer import DeveloperParts
from lamplighter.core.event_types import CHECK_VERDICT, MODEL_REQUEST
from lamplighter.ports import Event, Failure, OccurrenceRow
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal
from tests.link.made_events import Log
from tests.link.version_kit import VersionLink, stored, version_link

RULE_LINE = '\n[[policy.rules]]\nid = "mail_out"\ndecision = "allow"\ntool = "shell"\n'
JOB = "made-up-job"


@dataclasses.dataclass
class Bench:
    """A link on the version's stores and a job ledger, and two stored configs."""

    link: VersionLink
    jobs: InMemoryJobLedger
    first: str
    second: str

    @property
    def context(self) -> LinkContext:
        return self.link.context

    def compare(self, first: str, second: str) -> object:
        params = records.RecordCompareParams(first=first, second=second)
        return asyncio.run(record_compare(self.context, params))

    def first_failure(self, job: str = JOB) -> records.RecordFirstFailureReturns:
        params = records.RecordFirstFailureParams(job=job)
        found = asyncio.run(record_first_failure(self.context, params))
        assert isinstance(found, records.RecordFirstFailureReturns), found
        return found

    def ran(self, session: str, *runs: tuple[str, ...]) -> None:
        """Save a session whose runs each have a config and a check's outcome.

        A run is the job's unless a fourth item names what started it.
        """
        log = Log(session=session)
        events: list[Event] = [log.started()]
        for run_id, config_id, outcome, *started_by in runs:
            trigger = started_by[0] if started_by else "job"
            events.append(log.run(run_id, config_id=config_id, trigger=trigger))
            events.append(log.in_run(CHECK_VERDICT, {"outcome": outcome}, run_id))
        self.link.saved(events)


def bench(tmp_path: Path) -> Bench:
    link = version_link(tmp_path)
    jobs = InMemoryJobLedger()
    developer = DeveloperParts(memory=InMemoryMemoryStore(), jobs=jobs, bench=None)
    own = OwnParts([link.stores, developer])
    link.context = dataclasses.replace(link.context, own=own)
    draft = read_draft(link.stores.settings)
    assert not isinstance(draft, str), draft
    first = stored(link.stores, draft.record)
    link.edit(RULE_LINE)
    draft = read_draft(link.stores.settings)
    assert not isinstance(draft, str), draft
    return Bench(link, jobs, first, stored(link.stores, draft.record))


def asked(log: Log, run_id: str, size: int = 900) -> Event:
    payload = {
        "model_name": "made-up-model",
        "built_under": "u" * 64,
        "size_bytes": size,
    }
    return log.in_run(MODEL_REQUEST, payload, run_id)


def two_runs(
    bench: Bench, second_config: str, second_size: int, code: str = "made-up-later"
) -> None:
    # The first run asked once and was answered; the second, in another
    # session, was cut off after its request.
    one, two = Log(session="a" * 64), Log(session="b" * 64)
    bench.link.saved(
        [
            one.started(),
            one.run(config_id=bench.first),
            asked(one, "run-1"),
            one.replied(),
        ]
    )
    bench.link.saved(
        [
            two.started(),
            two.run("run-b", config_id=second_config, code_revision=code),
            asked(two, "run-b", second_size),
        ]
    )


def test_two_runs_differ_in_config_code_and_the_first_call(tmp_path: Path) -> None:
    b = bench(tmp_path)
    two_runs(b, b.second, 950)
    compared = b.compare("run-1", "run-b")
    assert isinstance(compared, records.RecordCompareReturns), compared
    difference = compared.difference
    assert (difference.config_differs, difference.code_differs) == (True, True)
    # The parts are those `config.diff` gives: the rules, with one that
    # allows added, which loosens them.
    assert [(p.target, p.loosens) for p in difference.parts] == [("policy", True)]
    assert difference.first_step == 1
    assert difference.line is not None
    assert difference.line.text.endswith("900 bytes against 950.")


def test_a_config_no_longer_stored_has_no_parts_but_still_differs(
    tmp_path: Path,
) -> None:
    b = bench(tmp_path)
    two_runs(b, "f" * 64, 900, code="made-up-revision")
    compared = b.compare("run-1", "run-b")
    assert isinstance(compared, records.RecordCompareReturns), compared
    assert compared.difference.config_differs
    assert not compared.difference.code_differs
    assert compared.difference.parts == ()
    assert compared.difference.line is not None
    assert compared.difference.line.text == NOT_STORED
    # Each run made one call, of the same model, built under the same text
    # and of the same size, and neither reply asked for a tool.
    assert compared.difference.first_step is None


def test_a_run_compared_with_itself_differs_nowhere(tmp_path: Path) -> None:
    b = bench(tmp_path)
    two_runs(b, b.second, 900)
    compared = b.compare("run-1", "run-1")
    assert isinstance(compared, records.RecordCompareReturns), compared
    assert compared.difference == records.RunDifference(
        config_differs=False, code_differs=False, parts=()
    )


def test_a_run_not_saved_is_refused(tmp_path: Path) -> None:
    b = bench(tmp_path)
    two_runs(b, b.second, 900)
    for first, second in (("run-1", "run-x"), ("run-x", "run-1")):
        found = b.compare(first, second)
        assert isinstance(found, Refusal) and found.reason == "no_such", found


def row(session: str | None, due: str) -> OccurrenceRow:
    return OccurrenceRow(
        key=f"{JOB}@{due[:19]}Z",
        job_id=JOB,
        due_at=due,
        state="running" if session else "skipped",
        reason=None if session else "you",
        mode="on_time" if session else None,
        session_id=session,
        deliver_to="telegram",
        jobs_hash="a" * 64,
        job_hash="b" * 64,
        job_json="{}",
        claimed_at=due,
        ended_at=None if session else due,
    )


def test_runs_of_many_sessions_are_put_in_the_order_they_started(
    tmp_path: Path,
) -> None:
    b = bench(tmp_path)
    older, newer = "a" * 64, "b" * 64
    rows = [
        row(older, "2026-12-01T07:00:00.000Z"),
        row(None, "2026-12-02T07:00:00.000Z"),
        row(newer, "2026-12-03T07:00:00.000Z"),
    ]
    assert asyncio.run(b.jobs.record_tick(rows, {}, [])) is None
    # The ledger gives the newer session first; its run started after the
    # older one's.
    b.ran(older, ("run-1", b.first, "pass"))
    b.ran(newer, ("run-2", b.second, "fail"))
    found = b.first_failure()
    assert (found.failed_run, found.config) == ("run-2", b.second)
    assert (found.passed_run, found.before) == ("run-1", b.first)


def test_the_start_is_of_the_newest_stretch_and_unknowns_are_left_out(
    tmp_path: Path,
) -> None:
    b = bench(tmp_path)
    one = "a" * 64
    asyncio.run(b.jobs.record_tick([row(one, "2026-12-01T07:00:00.000Z")], {}, []))
    b.ran(
        one,
        ("run-1", b.first, "fail"),
        ("run-2", b.first, "pass"),
        # A run you start in the job's session is judged by another check.
        ("run-6", b.second, "fail", "message"),
        ("run-3", b.second, "unknown", "repair"),
        ("run-4", b.second, "fail"),
        ("run-5", b.second, "fail"),
    )
    # Another job's session is not read.
    b.ran("c" * 64, ("run-9", b.second, "fail"))
    found = b.first_failure()
    assert (found.failed_run, found.passed_run) == ("run-4", "run-2")
    assert (found.config, found.before) == (b.second, b.first)


def test_a_job_that_never_failed_or_never_ran_gives_nulls(tmp_path: Path) -> None:
    b = bench(tmp_path)
    one = "a" * 64
    asyncio.run(b.jobs.record_tick([row(one, "2026-12-01T07:00:00.000Z")], {}, []))
    b.ran(one, ("run-1", b.first, "pass"))
    for job in (JOB, "made-up-other-job"):
        found = b.first_failure(job)
        assert (found.config, found.failed_run, found.passed_run) == (None, None, None)


def test_a_ledger_that_fails_is_a_fault(tmp_path: Path) -> None:
    b = bench(tmp_path)
    b.jobs.fail_next = Failure(
        kind="unavailable", effect="none", message="made-up", source="test"
    )
    params = records.RecordFirstFailureParams(job=JOB)
    assert isinstance(asyncio.run(record_first_failure(b.context, params)), Failure)


def test_the_ledger_is_read_past_its_first_page(tmp_path: Path) -> None:
    b = bench(tmp_path)
    older, newer = "a" * 64, "b" * 64
    days = [
        f"2026-{1 + n // 28:02d}-{1 + n % 28:02d}T07:00:00.000Z" for n in range(201)
    ]
    # The pass is in the oldest row, which the first page of 200 leaves out.
    sessions = [older, *([None] * 199), newer]
    rows = [row(session, day) for session, day in zip(sessions, days, strict=True)]
    assert asyncio.run(b.jobs.record_tick(rows, {}, [])) is None
    b.ran(older, ("run-1", b.first, "pass"))
    b.ran(newer, ("run-2", b.second, "fail"))
    assert b.first_failure().passed_run == "run-1"
