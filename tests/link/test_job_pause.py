"""Pausing a job over the link: the jobs file says it is off, and since when."""

import asyncio
from collections.abc import Iterator
from pathlib import Path

import pytest

from lamplighter.app.jobs_file_lock import JOBS_FILE
from lamplighter.app.link.job_pause import FILE_PROBLEM, NO_SUCH_JOB, NOT_CLEAN
from lamplighter.core import NO_JOBS
from lamplighter.ports import Failure, JobsFile, read_jobs_file, utc_text
from tests.link.job_act_bench import JobActBench, job_act_bench
from tests.schedule_kit import RUN_LIMITS

TEXT = """v = 1
zone = "UTC"

[[jobs]]
id = "notes"
times = ["07:30"]
brief = "Read my made-up notes."  # each morning

[[jobs]]
id = "water"
every_minutes = 60
brief = "Remind me to drink water."
"""


class Bench(JobActBench):
    """The act bench, with the jobs file in the store's folder."""

    folder: Path

    def text(self) -> str:
        return (self.folder / JOBS_FILE).read_text()

    def jobs(self) -> JobsFile:
        found = read_jobs_file((self.folder / JOBS_FILE).read_bytes(), RUN_LIMITS)
        assert not isinstance(found, Failure), found
        return found


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Bench]:
    (tmp_path / JOBS_FILE).write_text(TEXT)
    # The pause reads the file itself, not the jobs the ticker has read.
    made = job_act_bench(tmp_path, lambda: NO_JOBS)
    found = Bench(**vars(made))
    found.folder = tmp_path
    yield found
    made.connection.close()


def test_a_pause_writes_the_job_off_and_when(bench: Bench) -> None:
    answer = bench.answered("job.pause", job="water")
    assert isinstance(answer["at_pos"], int)
    at = utc_text(bench.clock.now())
    assert bench.text() == TEXT + f'enabled = false\npaused_at = "{at}"\n'
    notes, water = bench.jobs().jobs
    assert (notes.enabled, water.enabled, water.paused_at) == (True, False, at)
    assert asyncio.run(bench.acts.find("req-1")) is not None


def test_a_job_already_paused_keeps_when_it_was_paused(bench: Bench) -> None:
    bench.answered("job.pause", job="notes")
    first = bench.text()
    bench.clock.wall = bench.clock.wall.replace(hour=11)
    # Sent again, the first answer is given, and so is a new press.
    bench.answered("job.pause", job="notes")
    bench.answered("job.pause", "req-2", job="notes")
    assert bench.text() == first


def test_a_job_paused_by_hand_stays_with_no_time(bench: Bench) -> None:
    by_hand = TEXT.replace("# each morning", "# each morning\nenabled = false")
    (bench.folder / JOBS_FILE).write_text(by_hand)
    bench.answered("job.pause", job="notes")
    assert bench.text() == by_hand
    assert bench.jobs().jobs[0].paused_at is None


@pytest.mark.parametrize("text", [TEXT, None])
def test_a_job_not_in_the_file_is_refused(bench: Bench, text: str | None) -> None:
    if text is None:
        (bench.folder / JOBS_FILE).unlink()
    refused = bench.refused("job.pause", job="tea")
    assert (refused.reason, refused.message.text) == ("no_such", NO_SUCH_JOB)
    # Refused, the request is not remembered, so it may be sent again.
    assert asyncio.run(bench.acts.find("req-1")) is None


def test_a_file_with_a_problem_is_not_changed(bench: Bench) -> None:
    broken = TEXT.replace("every_minutes = 60", "every_minutes = 0")
    (bench.folder / JOBS_FILE).write_text(broken)
    refused = bench.refused("job.pause", job="notes")
    assert (refused.reason, refused.message.text) == ("bad_job", FILE_PROBLEM)
    assert bench.text() == broken


def test_a_job_whose_table_cannot_be_changed_cleanly_is_left_as_it_is(
    bench: Bench,
) -> None:
    tricky = TEXT.replace(
        '"Read my made-up notes."  # each morning',
        '"""Look at my notes.\nenabled = true\n"""',
    )
    (bench.folder / JOBS_FILE).write_text(tricky)
    refused = bench.refused("job.pause", job="notes")
    assert (refused.reason, refused.message.text) == ("bad_job", NOT_CLEAN)
    assert bench.text() == tricky
