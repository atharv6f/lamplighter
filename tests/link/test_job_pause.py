"""Pausing and resuming a job over the link: the jobs file says it, and since when."""

import asyncio
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import InMemoryRolloutLedger
from lamplighter.app.jobs_file_lock import JOBS_FILE
from lamplighter.app.link.job_pause import (
    CHANGED,
    FILE_PROBLEM,
    NO_SUCH_JOB,
    NOT_CLEAN,
    NOT_CLEAN_ON,
)
from lamplighter.core import NO_JOBS
from lamplighter.ports import (
    Failure,
    JobsFile,
    JsonObject,
    RolloutRow,
    job_hash,
    job_json,
    read_jobs_file,
    utc_text,
)
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import Challenge, Confirm, PresenceProof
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


class Meddling(InMemoryRolloutLedger):
    """A rollout ledger that runs `meddle` at its next read, once."""

    meddle: Callable[[], object] | None = None

    async def rows(self) -> Sequence[RolloutRow] | Failure:
        if self.meddle is not None:
            meddle, self.meddle = self.meddle, None
            meddle()
        return await super().rows()


class Bench(JobActBench):
    """The act bench, with the jobs file in the store's folder."""

    folder: Path
    rollout: Meddling

    def text(self) -> str:
        return (self.folder / JOBS_FILE).read_text()

    def jobs(self) -> JobsFile:
        found = read_jobs_file((self.folder / JOBS_FILE).read_bytes(), RUN_LIMITS)
        assert not isinstance(found, Failure), found
        return found

    def hash_of(self, job_id: str) -> str:
        """Give the job's hash as the job list shows it."""
        jobs = self.jobs()
        job = next(one for one in jobs.jobs if one.id == job_id)
        return job_hash(job_json(job, jobs.zone))

    def challenged(self, job_id: str, shown: str | None = None) -> Challenge:
        """Ask to resume the job and give the challenge the service answers."""
        refused = self.refused(
            "job.resume", job=job_id, job_hash=shown or self.hash_of(job_id)
        )
        assert refused.reason == "confirmation_needed", refused
        assert refused.challenge is not None
        return refused.challenge

    def resume(
        self, job_id: str, shown: str, confirm: Confirm
    ) -> JsonObject | Refusal | Failure:
        """Send the resume again with the challenge's answer."""
        return self.press("job.resume", job=job_id, job_hash=shown, confirm=confirm)


def shown_by(challenge: Challenge) -> Confirm:
    """Answer a challenge with your presence shown."""
    return Confirm(challenge=challenge.id, proof=PresenceProof(by="touch_id"))


def lines_of(challenge: Challenge) -> list[str]:
    return [line.text for line in challenge.statement]


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Bench]:
    (tmp_path / JOBS_FILE).write_text(TEXT)
    # The pause reads the file itself, not the jobs the ticker has read.
    rollout = Meddling()
    made = job_act_bench(tmp_path, lambda: NO_JOBS, rollout)
    found = Bench(**vars(made))
    found.folder = tmp_path
    found.rollout = rollout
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


PAUSED = TEXT + 'enabled = false\npaused_at = "2026-11-25T09:00:00.000Z"\n'


def test_a_resume_says_what_it_turns_on_and_takes_your_presence(
    bench: Bench,
) -> None:
    (bench.folder / JOBS_FILE).write_text(PAUSED)
    shown = bench.hash_of("water")
    challenge = bench.challenged("water")
    assert (challenge.level, challenge.why) == ("strong", "adds_power")
    assert lines_of(challenge) == [
        "Turn water back on. Each run of it does this:",
        "Remind me to drink water.",
        "No version is in use, so a run cannot start.",
        "It has not run yet.",
        "No missed time runs at once.",
    ]
    pressed = Confirm(challenge=challenge.id)
    refused = bench.resume("water", shown, pressed)
    assert isinstance(refused, Refusal) and refused.reason == "proof_refused"
    assert bench.text() == PAUSED
    answer = bench.resume("water", shown, shown_by(challenge))
    assert isinstance(answer, dict) and isinstance(answer["at_pos"], int), answer
    # Both keys are gone, and the rest of the file is as it was.
    assert bench.text() == TEXT


def test_a_pause_then_a_resume_gives_back_the_same_file(bench: Bench) -> None:
    bench.answered("job.pause", "req-0", job="notes")
    shown = bench.hash_of("notes")
    challenge = bench.challenged("notes")
    assert isinstance(bench.resume("notes", shown, shown_by(challenge)), dict)
    assert bench.text() == TEXT


def test_a_resume_of_a_job_you_saw_otherwise_is_refused(bench: Bench) -> None:
    (bench.folder / JOBS_FILE).write_text(PAUSED)
    refused = bench.refused("job.resume", job="water", job_hash="0" * 64)
    assert refused.reason == "changed_since_shown"
    assert bench.text() == PAUSED


def test_a_job_changed_after_the_challenge_is_not_resumed(bench: Bench) -> None:
    (bench.folder / JOBS_FILE).write_text(PAUSED)
    shown = bench.hash_of("water")
    challenge = bench.challenged("water")
    changed = PAUSED.replace("drink water", "drink tea")
    (bench.folder / JOBS_FILE).write_text(changed)
    refused = bench.resume("water", shown, shown_by(challenge))
    assert isinstance(refused, Refusal) and refused.reason == "changed_since_shown"
    assert bench.text() == changed


def test_a_job_changed_while_the_resume_is_planned_is_not_resumed(
    bench: Bench,
) -> None:
    (bench.folder / JOBS_FILE).write_text(PAUSED)
    shown = bench.hash_of("water")
    challenge = bench.challenged("water")
    changed = PAUSED.replace("drink water", "drink tea")
    # The plan has read the job when the ledger is read, so the change
    # lands between the plan and the write.
    bench.rollout.meddle = lambda: (bench.folder / JOBS_FILE).write_text(changed)
    refused = bench.resume("water", shown, shown_by(challenge))
    assert isinstance(refused, Refusal)
    assert (refused.reason, refused.message.text) == ("changed_since_shown", CHANGED)
    assert bench.text() == changed


def test_a_job_turned_on_while_the_resume_is_planned_is_its_end_state(
    bench: Bench,
) -> None:
    (bench.folder / JOBS_FILE).write_text(PAUSED)
    shown = bench.hash_of("water")
    challenge = bench.challenged("water")
    # Turned back on by hand, the job is where the resume would leave it.
    bench.rollout.meddle = lambda: (bench.folder / JOBS_FILE).write_text(TEXT)
    assert isinstance(bench.resume("water", shown, shown_by(challenge)), dict)
    assert bench.text() == TEXT


def test_a_job_that_is_on_already_is_left_as_it_is(bench: Bench) -> None:
    shown = bench.hash_of("notes")
    challenge = bench.challenged("notes")
    assert lines_of(challenge) == ["notes is on already. Nothing changes."]
    assert isinstance(bench.resume("notes", shown, shown_by(challenge)), dict)
    assert bench.text() == TEXT


def test_a_paused_table_that_cannot_be_changed_cleanly_stays_off(
    bench: Bench,
) -> None:
    tricky = PAUSED.replace(
        '"Remind me to drink water."', '"""Remind me.\nenabled = false\n"""'
    )
    (bench.folder / JOBS_FILE).write_text(tricky)
    shown = bench.hash_of("water")
    challenge = bench.challenged("water")
    refused = bench.resume("water", shown, shown_by(challenge))
    assert isinstance(refused, Refusal)
    assert (refused.reason, refused.message.text) == ("bad_job", NOT_CLEAN_ON)
    assert bench.text() == tricky


def test_a_resume_of_a_job_not_in_the_file_is_refused(bench: Bench) -> None:
    refused = bench.refused("job.resume", job="tea", job_hash="0" * 64)
    assert (refused.reason, refused.message.text) == ("no_such", NO_SUCH_JOB)
