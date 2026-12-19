"""Where a job's check began to fail: the start of the newest stretch of failures."""

from lamplighter.core.check_began_failing import RunChecked, began_failing


def runs(outcomes: str) -> list[RunChecked]:
    # One run for each letter: P passed, F failed, each under its own config.
    return [
        RunChecked(run_id=f"run-{n}", config_id=f"config-{n}", passed=letter == "P")
        for n, letter in enumerate(outcomes, start=1)
    ]


def test_a_job_that_never_failed_has_no_start() -> None:
    assert began_failing(runs("PPP")) is None
    assert began_failing([]) is None


def test_the_start_is_the_first_failure_after_the_last_pass() -> None:
    found = began_failing(runs("PPFF"))
    assert found is not None
    assert found.failed.run_id == "run-3"
    assert found.passed is not None and found.passed.config_id == "config-2"


def test_an_older_stretch_does_not_count_once_a_pass_came_after_it() -> None:
    found = began_failing(runs("FPPFP"))
    assert found is not None
    assert (found.failed.run_id, found.passed) == ("run-4", runs("FPPFP")[2])


def test_a_job_that_failed_from_its_first_run_has_no_pass_before() -> None:
    found = began_failing(runs("FF"))
    assert found is not None
    assert (found.failed.run_id, found.passed) == ("run-1", None)
