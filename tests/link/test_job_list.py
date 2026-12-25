"""The jobs as the link gives them: each job, a failing file's problem, the mark."""

import asyncio
import dataclasses
from pathlib import Path

from lamplighter.adapters.in_memory import (
    InMemoryEventLog,
    InMemoryInbox,
    InMemoryRolloutLedger,
)
from lamplighter.app.link import JobsParts, LinkContext, OwnParts, SignalHub
from lamplighter.app.link.handlers import MARKS
from lamplighter.app.link.jobs import job_list
from lamplighter.app.link.marks import marks_of
from lamplighter.core import JobsReading
from lamplighter.core.link import jobs_mark
from lamplighter.ports import (
    Failure,
    JobLimits,
    JobsFile,
    JobSkip,
    read_jobs_file,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import TEXT_CHARS
from lamplighter.ports.owner_records import JobListParams, JobListReturns, Status
from tests.fake_clock import FakeClock
from tests.link.feeds import quiet_feed
from tests.link.no_operations import no_long_work
from tests.link.outbox_parts import outbox_parts
from tests.link.settings_kit import settings_parts
from tests.skipping_ledger import SkippingLedger

LIMIT = 200_000
LIMITS = JobLimits(max_steps=30, max_seconds=600, max_micro_dollars=1_000_000)
# The fake clock starts on Thursday 2026-11-26 at 07:35:12 UTC.
JOBS = """v = 1
zone = "Europe/Lisbon"

[[jobs]]
id = "weekday-notes"
times = ["07:30", "18:00"]
days = ["mon", "tue", "wed", "thu", "fri"]
brief = "Sum up my made-up notes."
channel = "mac"
private = true
permission_mode = "read_only"
telling = "news_or_problem"
skill = "weekly-report"
from_chat = "chat-1"
max_steps = 12

[[jobs]]
id = "page-watch"
every_minutes = 60
brief = "Tell me what changed on the made-up page."
outside = true
wake_on_change = ["https://example.com/made-up"]

[[jobs]]
id = "inbox-look"
once = "2026-12-24 09:00"
brief = "Look at the made-up inbox."
wake_test = "inbox-new"
enabled = false
"""


def jobs_of(text: str) -> JobsFile:
    found = read_jobs_file(text.encode(), LIMITS)
    assert not isinstance(found, Failure), found
    return found


@dataclasses.dataclass
class Bench:
    """A link context whose jobs come from `reading`, with a store folder of its own."""

    folder: Path
    reading: JobsReading
    ledger: SkippingLedger = dataclasses.field(default_factory=SkippingLedger)
    clock: FakeClock = dataclasses.field(default_factory=FakeClock)

    def context(self) -> LinkContext:
        log = InMemoryEventLog({}, LIMIT)
        hub = SignalHub()
        parts = JobsParts(
            self.ledger,
            lambda: self.reading,
            self.folder,
            LIMITS,
            InMemoryRolloutLedger(),
        )
        return LinkContext(
            log=log,
            status=_no_status,
            inbox=InMemoryInbox(LIMIT),
            feed=quiet_feed(log),
            signals=hub,
            ahead=lambda: {},
            **vars(outbox_parts(log, self.clock)),
            settings=settings_parts(),
            operations=no_long_work(hub),
            marks=MARKS,
            own=OwnParts([parts]),
        )

    def listed(self) -> JobListReturns:
        found = asyncio.run(job_list(self.context(), JobListParams()))
        assert isinstance(found, JobListReturns), found
        return found

    def mark(self) -> str:
        found = asyncio.run(marks_of(self.context(), ["jobs"]))
        assert not isinstance(found, Failure), found
        return found["jobs"]

    def script(self, name: str, data: bytes) -> None:
        (self.folder / "checks").mkdir(exist_ok=True)
        (self.folder / "checks" / f"{name}.sh").write_bytes(data)


async def _no_status() -> Status | Failure:
    raise AssertionError("the jobs read no status")


def in_force(text: str) -> JobsReading:
    return JobsReading(jobs_of(text), problem=None, failing_hash=None)


def test_the_jobs_come_in_the_file_s_order_with_every_default_filled_in(
    tmp_path: Path,
) -> None:
    found = Bench(tmp_path, in_force(JOBS)).listed()
    assert [job.id for job in found.jobs] == [
        "weekday-notes",
        "page-watch",
        "inbox-look",
    ]
    assert (found.drafts, found.problem) == ((), None)
    notes = found.jobs[0]
    assert notes.times == ("07:30", "18:00")
    assert notes.days == ("mon", "tue", "wed", "thu", "fri")
    assert (notes.zone, notes.reply_place, notes.private) == (
        "Europe/Lisbon",
        "mac",
        True,
    )
    assert (notes.mode, notes.telling) == ("read_only", "news_or_problem")
    assert found.jobs[1].telling == "always"
    assert [job.skill for job in found.jobs[:2]] == ["weekly-report", None]
    assert [job.from_chat for job in found.jobs[:2]] == ["chat-1", None]
    assert notes.limits == records.JobLimits(steps=12, seconds=600, cost=1_000_000)
    assert (notes.catch_up_hours, notes.wait_hours) == (12, 72)
    assert notes.check == "claims"
    assert notes.first_look is None
    assert notes.brief.text == "Sum up my made-up notes."
    assert notes.brief.source == "you"
    # Thursday in Lisbon, which is on UTC in winter: 07:30 is gone, 18:00 next.
    assert notes.next_due == "2026-11-26T18:00:00.000Z"


def test_a_job_set_up_after_outside_text_shows_its_brief_as_from_outside(
    tmp_path: Path,
) -> None:
    watch = Bench(tmp_path, in_force(JOBS)).listed().jobs[1]
    assert watch.read_outside
    assert watch.brief.source == "outside"
    assert watch.reply_place == "phone"
    assert watch.days is None
    assert watch.first_look == records.FirstLook(
        script=None, addresses=("https://example.com/made-up",)
    )
    assert watch.next_due == "2026-11-26T08:00:00.000Z"


def test_a_paused_job_is_due_never_and_shows_its_first_look_s_script(
    tmp_path: Path,
) -> None:
    bench = Bench(tmp_path, in_force(JOBS))
    bench.script("inbox-new", b"#!/bin/sh\ntest -s made-up-inbox\n")
    look = bench.listed().jobs[2]
    assert (look.enabled, look.next_due, look.once) == (
        False,
        None,
        "2026-12-24 09:00",
    )
    assert look.first_look is not None
    script = look.first_look.script
    assert script is not None
    assert script.text == "#!/bin/sh\ntest -s made-up-inbox\n"
    assert (script.source, script.cut) == ("outside", False)


def test_a_first_look_whose_script_is_gone_still_names_the_look(
    tmp_path: Path,
) -> None:
    look = Bench(tmp_path, in_force(JOBS)).listed().jobs[2]
    assert look.first_look == records.FirstLook(script=None, addresses=())


def test_a_script_past_the_link_s_limit_is_cut_and_marked_so(tmp_path: Path) -> None:
    bench = Bench(tmp_path, in_force(JOBS))
    bench.script("inbox-new", b"#" * (TEXT_CHARS + 5) + b"\xff")
    look = bench.listed().jobs[2]
    assert look.first_look is not None and look.first_look.script is not None
    assert look.first_look.script.text == "#" * TEXT_CHARS
    assert look.first_look.script.cut


def test_a_coding_job_is_judged_by_its_repository_s_tests(tmp_path: Path) -> None:
    coding = dataclasses.replace(
        jobs_of(JOBS).jobs[1], code="shop", wake_on_change=None
    )
    reading = JobsReading(JobsFile("UTC", (coding,), "b" * 64), None, None)
    (found,) = Bench(tmp_path, reading).listed().jobs
    assert (found.repo, found.base, found.check) == ("shop", None, "tests:shop")


def test_a_failing_file_keeps_its_jobs_in_force_and_says_what_is_wrong(
    tmp_path: Path,
) -> None:
    line = 'jobs.toml, job "page-watch": every_minutes must divide 1440'
    reading = JobsReading(jobs_of(JOBS), problem=line, failing_hash="c" * 64)
    found = Bench(tmp_path, reading).listed()
    assert len(found.jobs) == 3
    assert found.problem is not None
    assert (found.problem.text, found.problem.source) == (line, "harness")


def test_with_no_version_ever_in_force_there_are_no_jobs(tmp_path: Path) -> None:
    reading = JobsReading(None, problem="jobs.toml: made up", failing_hash="c" * 64)
    found = Bench(tmp_path, reading).listed()
    assert found.jobs == ()
    assert found.problem is not None


def test_the_mark_is_the_answer_s_and_moves_only_when_the_answer_does(
    tmp_path: Path,
) -> None:
    bench = Bench(tmp_path, in_force(JOBS))
    first = bench.mark()
    assert bench.listed().rev == first
    assert bench.mark() == first
    bench.reading = in_force(JOBS.replace("Sum up", "Sum up all"))
    moved = bench.mark()
    assert moved != first
    bench.script("inbox-new", b"#!/bin/sh\nexit 0\n")
    scripted = bench.mark()
    assert scripted != moved
    bench.ledger.skipped = (JobSkip("page-watch", "2026-11-26T08:00:00.000Z"),)
    skipped = bench.mark()
    assert skipped != scripted
    bench.reading = dataclasses.replace(bench.reading, problem="made up")
    assert bench.mark() != skipped


def test_a_ledger_that_fails_fails_the_read_and_the_mark(tmp_path: Path) -> None:
    bench = Bench(tmp_path, in_force(JOBS))
    broken = Failure(kind="unavailable", effect="none", message="made up", source="T")
    bench.ledger.skipped = broken
    assert asyncio.run(job_list(bench.context(), JobListParams())) == broken
    assert asyncio.run(marks_of(bench.context(), ["jobs"])) == broken


def test_a_link_with_no_jobs_wired_marks_them_as_none(tmp_path: Path) -> None:
    context = dataclasses.replace(
        Bench(tmp_path, in_force(JOBS)).context(), own=OwnParts()
    )
    found = asyncio.run(marks_of(context, ["jobs"]))
    assert found == {"jobs": jobs_mark((), (), None, ())}
