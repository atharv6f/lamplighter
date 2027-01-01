"""Pausing, ending and resuming a job over the link, and what each saves."""

import asyncio
import dataclasses
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import InMemoryRolloutLedger
from lamplighter.app.link.job_pause import CHANGED, DAY_PASSED, NOT_A_DAY
from lamplighter.app.link.saved_job import NO_SUCH_JOB
from lamplighter.ports import (
    Failure,
    JsonObject,
    RolloutRow,
    ScheduledJob,
    SendLine,
    ToldLine,
    Until,
    job_hash,
    job_json,
    utc_text,
)
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import Challenge, Confirm, PresenceProof
from scripts.made_up_jobs import jobs_in, write_jobs
from tests.link.job_act_bench import JobActBench, job_act_bench
from tests.schedule_kit import paused

NOTES, WATER = jobs_in("""
zone = "UTC"

[[jobs]]
id = "notes"
times = ["07:30"]
brief = "Read my made-up notes."

[[jobs]]
id = "water"
every_minutes = 60
brief = "Remind me to drink water."
""")
OFF = paused(WATER)
TEA = dataclasses.replace(OFF, told=(ToldLine("Remind me to drink tea."),))
# The bench's clock starts on Thursday 2026-11-26 at 07:35:12 UTC.
TODAY, TOMORROW = "2026-11-26", "2026-11-27"


class Meddling(InMemoryRolloutLedger):
    """A rollout ledger that runs `meddle` at its next read, once."""

    meddle: Callable[[], object] | None = None

    async def rows(self) -> Sequence[RolloutRow] | Failure:
        if self.meddle is not None:
            meddle, self.meddle = self.meddle, None
            meddle()
        return await super().rows()


class Bench(JobActBench):
    """The act bench, on a store that holds the two jobs."""

    folder: Path
    rollout: Meddling

    def save(self, *jobs: ScheduledJob) -> None:
        """Make these the jobs, as another writer of the store would."""
        write_jobs(self.folder, jobs)

    def hash_of(self, job_id: str) -> str:
        """Give the job's hash as the job list shows it."""
        return job_hash(job_json(self.job(job_id)))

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
    rollout = Meddling()
    made = job_act_bench(tmp_path, (NOTES, WATER), rollout)
    found = Bench(**vars(made))
    found.folder = tmp_path
    found.rollout = rollout
    yield found
    made.connection.close()


def test_a_pause_saves_the_job_off_and_since_when(bench: Bench) -> None:
    answer = bench.answered("job.pause", job="water")
    assert isinstance(answer["at_pos"], int)
    at = utc_text(bench.clock.now())
    assert bench.job("water") == dataclasses.replace(WATER, paused_at=at)
    assert bench.job("notes") == NOTES
    assert asyncio.run(bench.acts.find("req-1")) is not None


def test_a_job_already_paused_keeps_when_it_was_paused(bench: Bench) -> None:
    bench.answered("job.pause", job="notes")
    first = bench.job("notes")
    bench.clock.wall = bench.clock.wall.replace(hour=11)
    # Sent again, the first answer is given, and so is a new press.
    bench.answered("job.pause", job="notes")
    bench.answered("job.pause", "req-2", job="notes")
    # Nor does a day given now end the pause sooner.
    bench.answered("job.pause", "req-3", job="notes", until=TOMORROW)
    assert bench.job("notes") == first


def test_a_pause_up_to_a_day_says_the_day_it_goes_on_again(bench: Bench) -> None:
    bench.answered("job.pause", job="water", until=TOMORROW)
    assert bench.job("water").paused_until == TOMORROW


@pytest.mark.parametrize(
    ("until", "words"),
    [("tomorrow", NOT_A_DAY), (TODAY, DAY_PASSED), ("2026-11-25", DAY_PASSED)],
)
def test_a_pause_up_to_no_day_to_come_is_refused(
    bench: Bench, until: str, words: str
) -> None:
    refused = bench.refused("job.pause", job="water", until=until)
    assert (refused.reason, refused.message.text) == ("bad_job", words)
    assert bench.job("water") == WATER


@pytest.mark.parametrize("call", ["job.pause", "job.end", "job.keep_on"])
def test_a_job_that_is_not_there_is_refused(bench: Bench, call: str) -> None:
    words = {"words": "when I drink enough"} if call == "job.keep_on" else {}
    refused = bench.refused(call, job="tea", **words)
    assert (refused.reason, refused.message.text) == ("no_such", NO_SUCH_JOB)
    # Refused, the request is not remembered, so it may be sent again.
    assert asyncio.run(bench.acts.find("req-1")) is None


def test_an_ended_job_stays_and_says_when_it_ended(bench: Bench) -> None:
    bench.save(NOTES, OFF)
    bench.answered("job.end", job="water")
    at = utc_text(bench.clock.now())
    # It is over, and no longer paused.
    assert bench.job("water") == dataclasses.replace(WATER, ended_at=at)
    bench.clock.wall = bench.clock.wall.replace(hour=11)
    bench.answered("job.end", "req-2", job="water")
    # A job that has ended has nothing to pause.
    bench.answered("job.pause", "req-3", job="water")
    assert bench.job("water").ended_at == at
    assert bench.job("water").paused_at is None


def test_a_job_you_keep_going_saves_the_words_it_was_over_by(bench: Bench) -> None:
    words = "when I drink enough"
    going = dataclasses.replace(WATER, until=Until("2027-01-04", words))
    bench.save(NOTES, going)
    answer = bench.answered("job.keep_on", job="water", words=words)
    assert isinstance(answer["at_pos"], int)
    kept = dataclasses.replace(going, kept_on=words)
    assert bench.job("water") == kept
    # Pressed once more, it changes nothing.
    bench.answered("job.keep_on", "req-2", job="water", words=words)
    assert bench.job("water") == kept


@pytest.mark.parametrize(
    "until", [None, Until("2027-01-04"), Until(words="when it is spring")]
)
def test_a_job_is_kept_going_only_on_the_words_you_saw(
    bench: Bench, until: Until | None
) -> None:
    now = dataclasses.replace(WATER, until=until)
    bench.save(NOTES, now)
    refused = bench.refused("job.keep_on", job="water", words="when I drink enough")
    assert (refused.reason, refused.message.text) == ("changed_since_shown", CHANGED)
    assert bench.job("water") == now


def test_an_ended_job_turned_back_on_has_no_last_day_that_passed(bench: Bench) -> None:
    over = dataclasses.replace(
        WATER, until=Until("2026-11-20", "when I drink enough"), ended_at=None
    )
    bench.save(NOTES, over)
    shown = bench.hash_of("water")
    challenge = bench.challenged("water")
    # Your yes is told that nothing ends the job after it.
    gone = "Its last day, 2026-11-20, has passed and goes. It has none then."
    assert gone in lines_of(challenge)
    assert isinstance(bench.resume("water", shown, shown_by(challenge)), dict)
    assert bench.job("water").until == Until(None, "when I drink enough")


def test_a_resume_says_what_it_turns_on_and_takes_your_press(
    bench: Bench,
) -> None:
    bench.save(NOTES, OFF)
    shown = bench.hash_of("water")
    challenge = bench.challenged("water")
    assert (challenge.level, challenge.why) == ("press", None)
    assert lines_of(challenge) == [
        "Turn water back on. Each run of it does this:",
        "Remind me to drink water.",
        "No version is in use, so a run cannot start.",
        "It has not run yet.",
        "No missed time runs at once.",
    ]
    assert bench.job("water") == OFF
    answer = bench.resume("water", shown, Confirm(challenge=challenge.id))
    assert isinstance(answer, dict) and isinstance(answer["at_pos"], int), answer
    assert bench.job("water") == WATER


def test_a_job_that_sends_by_itself_is_turned_on_with_your_presence(
    bench: Bench,
) -> None:
    line = SendLine(tool="chat__post", to="C1", name="#club", most=1)
    off = dataclasses.replace(OFF, connector_tools=("chat__post",), sends=(line,))
    bench.save(off)
    shown = bench.hash_of("water")
    challenge = bench.challenged("water")
    assert (challenge.level, challenge.why) == ("strong", "adds_power")
    pressed = Confirm(challenge=challenge.id)
    refused = bench.resume("water", shown, pressed)
    assert isinstance(refused, Refusal) and refused.reason == "proof_refused"
    assert bench.job("water") == off
    assert isinstance(bench.resume("water", shown, shown_by(challenge)), dict)
    assert bench.job("water").paused_at is None


def test_a_pause_up_to_a_day_then_a_resume_gives_back_the_same_job(
    bench: Bench,
) -> None:
    bench.answered("job.pause", "req-0", job="notes", until=TOMORROW)
    shown = bench.hash_of("notes")
    challenge = bench.challenged("notes")
    assert isinstance(bench.resume("notes", shown, shown_by(challenge)), dict)
    assert bench.job("notes") == NOTES


def test_a_resume_of_a_job_you_saw_otherwise_is_refused(bench: Bench) -> None:
    bench.save(NOTES, OFF)
    refused = bench.refused("job.resume", job="water", job_hash="0" * 64)
    assert refused.reason == "changed_since_shown"
    assert bench.job("water") == OFF


def test_a_job_changed_after_the_challenge_is_not_resumed(bench: Bench) -> None:
    bench.save(NOTES, OFF)
    shown = bench.hash_of("water")
    challenge = bench.challenged("water")
    bench.save(NOTES, TEA)
    refused = bench.resume("water", shown, shown_by(challenge))
    assert isinstance(refused, Refusal) and refused.reason == "changed_since_shown"
    assert bench.job("water") == TEA


def test_a_job_changed_while_the_resume_is_planned_is_not_resumed(
    bench: Bench,
) -> None:
    bench.save(NOTES, OFF)
    shown = bench.hash_of("water")
    challenge = bench.challenged("water")
    # The plan has read the job when the ledger is read, so the change
    # lands between the plan and the save.
    bench.rollout.meddle = lambda: bench.save(NOTES, TEA)
    refused = bench.resume("water", shown, shown_by(challenge))
    assert isinstance(refused, Refusal)
    assert (refused.reason, refused.message.text) == ("changed_since_shown", CHANGED)
    assert bench.job("water") == TEA


def test_a_job_that_is_on_already_is_left_as_it_is(bench: Bench) -> None:
    shown = bench.hash_of("notes")
    assert isinstance(bench.press("job.resume", job="notes", job_hash=shown), dict)
    assert bench.job("notes") == NOTES


def test_a_resume_of_a_job_that_is_not_there_is_refused(bench: Bench) -> None:
    refused = bench.refused("job.resume", job="tea", job_hash="0" * 64)
    assert (refused.reason, refused.message.text) == ("no_such", NO_SUCH_JOB)
