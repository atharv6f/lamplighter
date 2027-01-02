"""The jobs as the link gives them: each job, and the mark of them all."""

import asyncio
import dataclasses
from collections.abc import Sequence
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
from lamplighter.core.link import jobs_mark
from lamplighter.ports import (
    AtTimes,
    Every,
    Failure,
    JobSkip,
    ScheduledJob,
    ToldLine,
    Until,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import TEXT_CHARS
from lamplighter.ports.owner_records import JobListParams, JobListReturns, Status
from scripts.made_up_jobs import jobs_in
from tests.fake_clock import FakeClock
from tests.link.feeds import quiet_feed
from tests.link.no_operations import no_long_work
from tests.link.outbox_parts import outbox_parts
from tests.link.settings_kit import settings_parts
from tests.mail_start_kit import mail_job
from tests.no_changes import NoChanges
from tests.saved_jobs_kit import store_of
from tests.schedule_kit import NO_REPOS, paused
from tests.skipping_ledger import SkippingLedger
from tests.watch_kit import NoFindings

LIMIT = 200_000
# The fake clock starts on Thursday 2026-11-26 at 07:35:12 UTC.
JOBS = """
zone = "Europe/Lisbon"

[[jobs]]
id = "weekday-notes"
times = ["07:30", "18:00"]
days = ["mon", "tue", "wed", "thu", "fri"]
brief = "Sum up my made-up notes."
channel = "mac"
kept_here = true
permission_mode = "read_only"
telling = "news_or_problem"
skill = "weekly-report"
from_chat = "chat-1"
keeps = "a-00000000000a"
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
"""


NOTES, WATCH, LOOK = jobs_in(JOBS)
ALL = (NOTES, WATCH, paused(LOOK))


@dataclasses.dataclass
class Bench:
    """A link context on a store that holds `jobs`, with a folder of its own."""

    folder: Path
    jobs: Sequence[ScheduledJob] = ALL
    ledger: SkippingLedger = dataclasses.field(default_factory=SkippingLedger)
    clock: FakeClock = dataclasses.field(default_factory=FakeClock)

    def context(self) -> LinkContext:
        log = InMemoryEventLog({}, LIMIT)
        hub = SignalHub()
        parts = JobsParts(
            self.ledger,
            store_of(*self.jobs),
            self.folder,
            NO_REPOS,
            InMemoryRolloutLedger(),
            NoChanges(),
            NoFindings(),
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


def test_the_jobs_come_in_the_order_they_were_set_up_with_every_default_filled_in(
    tmp_path: Path,
) -> None:
    found = Bench(tmp_path).listed()
    assert [job.id for job in found.jobs] == [
        "weekday-notes",
        "page-watch",
        "inbox-look",
    ]
    assert found.drafts == ()
    notes = found.jobs[0]
    assert notes.times == ("07:30", "18:00")
    assert notes.days == ("mon", "tue", "wed", "thu", "fri")
    assert (notes.zone, notes.reply_place, notes.kept_here) == (
        "Europe/Lisbon",
        "mac",
        True,
    )
    assert (notes.mode, notes.telling) == ("read_only", "news_or_problem")
    assert found.jobs[1].telling == "always"
    assert [job.skill for job in found.jobs[:2]] == ["weekly-report", None]
    assert [job.from_chat for job in found.jobs[:2]] == ["chat-1", None]
    assert [job.keeps for job in found.jobs[:2]] == ["a-00000000000a", None]
    assert notes.limits == records.JobLimits(steps=12, seconds=None, cost=None)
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
    watch = Bench(tmp_path).listed().jobs[1]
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
    bench = Bench(tmp_path)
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
    look = Bench(tmp_path).listed().jobs[2]
    assert look.first_look == records.FirstLook(script=None, addresses=())


def test_a_script_past_the_link_s_limit_is_cut_and_marked_so(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    bench.script("inbox-new", b"#" * (TEXT_CHARS + 5) + b"\xff")
    look = bench.listed().jobs[2]
    assert look.first_look is not None and look.first_look.script is not None
    assert look.first_look.script.text == "#" * TEXT_CHARS
    assert look.first_look.script.cut


def test_a_coding_job_is_judged_by_its_repository_s_tests(tmp_path: Path) -> None:
    coding = dataclasses.replace(WATCH, code="shop", wake_on_change=None)
    (found,) = Bench(tmp_path, (coding,)).listed().jobs
    assert (found.repo, found.base, found.check) == ("shop", None, "tests:shop")


def test_a_job_shows_its_name_what_it_was_told_and_when_it_is_over(
    tmp_path: Path,
) -> None:
    told = (ToldLine("Watch the page.", "chat-1", 4), ToldLine("Only the tides."))
    several = dataclasses.replace(
        WATCH,
        name="Tide page",
        told=told,
        starts=(AtTimes(("07:30",)), Every(720)),
        until=Until("2027-01-31", "when I move"),
        model="main",
        outside=False,
    )
    (found,) = Bench(tmp_path, (several,)).listed().jobs
    assert (found.name, found.model) == ("Tide page", "main")
    assert found.brief.text == "Watch the page.\nOnly the tides."
    assert found.told is not None and found.starts is not None
    assert [(one.text.text, one.chat, one.message) for one in found.told] == [
        ("Watch the page.", "chat-1", 4),
        ("Only the tides.", None, None),
    ]
    assert len(found.starts) == 2
    # Several starts fit none of the older fields, which say one.
    assert (found.times, found.every_minutes, found.once) == (None, None, None)
    assert found.until == records.JobUntil(date="2027-01-31", words="when I move")


def test_with_no_job_set_up_there_are_none(tmp_path: Path) -> None:
    assert Bench(tmp_path, ()).listed().jobs == ()


def test_the_mark_is_the_answer_s_and_moves_only_when_the_answer_does(
    tmp_path: Path,
) -> None:
    bench = Bench(tmp_path)
    first = bench.mark()
    assert bench.listed().rev == first
    assert bench.mark() == first
    bench.jobs = (dataclasses.replace(NOTES, name="Notes, all"), *ALL[1:])
    moved = bench.mark()
    assert moved != first
    bench.script("inbox-new", b"#!/bin/sh\nexit 0\n")
    scripted = bench.mark()
    assert scripted != moved
    bench.ledger.skipped = (JobSkip("page-watch", "2026-11-26T08:00:00.000Z"),)
    skipped = bench.mark()
    assert skipped != scripted


def test_a_ledger_that_fails_fails_the_read_and_the_mark(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    broken = Failure(kind="unavailable", effect="none", message="made up", source="T")
    bench.ledger.skipped = broken
    assert asyncio.run(job_list(bench.context(), JobListParams())) == broken
    assert asyncio.run(marks_of(bench.context(), ["jobs"])) == broken


def test_a_link_with_no_jobs_wired_marks_them_as_none(tmp_path: Path) -> None:
    context = dataclasses.replace(Bench(tmp_path).context(), own=OwnParts())
    found = asyncio.run(marks_of(context, ["jobs"]))
    assert found == {"jobs": jobs_mark((), (), ())}


def test_a_job_that_new_email_starts_says_how_and_has_no_time(tmp_path: Path) -> None:
    jobs = (mail_job(senders=("jo@larkspur.example",)),)
    (job,) = Bench(tmp_path, jobs).listed().jobs
    assert job.starts == (
        records.EmailStart(account="gmail", senders=("jo@larkspur.example",)),
    )
    older = (job.times, job.days, job.every_minutes, job.once, job.next_due)
    assert older == (None,) * 5 and job.enabled
