"""Which jobs are in force from one read of the jobs file to the next."""

from lamplighter.core.jobs_reading import NO_JOBS, first_reading, next_reading
from lamplighter.ports.jobs_file import JobLimits

LIMITS = JobLimits(max_steps=30, max_seconds=600, max_micro_dollars=1_000_000)
GOOD = b'v = 1\nzone = "UTC"\n[[jobs]]\nid = "a"\nevery_minutes = 60\nbrief = "x"\n'
OTHER = GOOD + b'[[jobs]]\nid = "b"\nevery_minutes = 30\nbrief = "y"\n'
BAD = GOOD + b'[[jobs]]\nid = "b"\nevery_minutes = 7\nbrief = "y"\n'


def test_a_good_file_is_put_in_force_and_saved_as_the_last_good() -> None:
    outcome = next_reading(NO_JOBS, GOOD, LIMITS)
    assert outcome.reading.in_force is not None
    assert [job.id for job in outcome.reading.in_force.jobs] == ["a"]
    assert outcome.last_good == GOOD
    assert not outcome.tell


def test_the_same_bytes_again_change_nothing_and_save_nothing() -> None:
    first = next_reading(NO_JOBS, GOOD, LIMITS).reading
    again = next_reading(first, GOOD, LIMITS)
    assert again.reading == first
    assert again.last_good is None


def test_a_file_with_one_bad_job_keeps_the_last_good_version_and_is_told_once() -> None:
    good = next_reading(NO_JOBS, GOOD, LIMITS).reading
    failed = next_reading(good, BAD, LIMITS)
    assert failed.reading.in_force == good.in_force
    assert (
        failed.reading.problem == 'jobs.toml: job "b": every_minutes must divide 1440.'
    )
    assert failed.tell
    assert failed.last_good is None
    again = next_reading(failed.reading, BAD, LIMITS)
    assert not again.tell
    assert again.reading == failed.reading


def test_a_fix_puts_the_new_version_in_force_and_clears_the_problem() -> None:
    good = next_reading(NO_JOBS, GOOD, LIMITS).reading
    failed = next_reading(good, BAD, LIMITS).reading
    fixed = next_reading(failed, OTHER, LIMITS)
    assert fixed.reading.problem is None
    assert fixed.reading.in_force is not None
    assert [job.id for job in fixed.reading.in_force.jobs] == ["a", "b"]
    assert fixed.last_good == OTHER


def test_a_missing_file_means_no_jobs_and_nothing_said() -> None:
    good = next_reading(NO_JOBS, GOOD, LIMITS).reading
    gone = next_reading(good, None, LIMITS)
    assert gone.reading == NO_JOBS
    assert not gone.tell
    assert gone.last_good is None


def test_a_file_never_valid_means_no_jobs() -> None:
    outcome = next_reading(NO_JOBS, BAD, LIMITS)
    assert outcome.reading.in_force is None
    assert outcome.tell


def test_at_start_a_failing_file_is_replaced_by_its_last_good_copy() -> None:
    outcome = first_reading(BAD, GOOD, LIMITS)
    assert outcome.reading.in_force is not None
    assert [job.id for job in outcome.reading.in_force.jobs] == ["a"]
    assert outcome.reading.problem is not None
    assert outcome.tell
    assert outcome.last_good is None


def test_at_start_with_neither_valid_there_are_no_jobs() -> None:
    outcome = first_reading(BAD, BAD, LIMITS)
    assert outcome.reading.in_force is None
    assert outcome.tell
    assert first_reading(BAD, None, LIMITS).reading.in_force is None


def test_at_start_a_good_file_is_read_as_at_any_read() -> None:
    outcome = first_reading(GOOD, OTHER, LIMITS)
    assert outcome.reading.in_force is not None
    assert [job.id for job in outcome.reading.in_force.jobs] == ["a"]
    assert outcome.last_good == GOOD
