"""What resuming a job would do, as facts and lines, from its last run."""

import dataclasses

from lamplighter.core.link import LastRun, changed_since, resume_lines
from lamplighter.ports import ToldLine
from lamplighter.ports.owner_records import ResumeFacts
from tests.schedule_kit import job

ON = "a" * 64
HASH = "1" * 64
CHECKED = dataclasses.replace(
    job("tidy", every_minutes=60), check="tidy", wake_test="anything-new"
)


def changed(
    last: LastRun | None, hashes: dict[str, str | None], in_use: str | None
) -> list[str]:
    return [line.text for line in changed_since(CHECKED, last, hashes, in_use)]


def test_a_job_that_never_ran_says_only_what_stops_a_run() -> None:
    assert changed(None, {"tidy": HASH, "anything-new": HASH}, ON) == []
    assert changed(None, {"tidy": None, "anything-new": HASH}, None) == [
        "Its check tidy is not in the checks folder, so a run is refused.",
        "No version is in use, so a run cannot start.",
    ]


def test_each_file_changed_since_the_last_run_is_said() -> None:
    last = LastRun(check_hash=HASH, wake_hash="missing", config=ON)
    assert changed(last, {"tidy": HASH, "anything-new": HASH}, ON) == [
        # The wake test was not there at the last claim and is now.
        "Its wake test anything-new changed since it last ran.",
    ]
    assert changed(last, {"tidy": "2" * 64, "anything-new": None}, ON) == [
        "Its check tidy changed since it last ran.",
        "Its wake test anything-new is not in the checks folder, so a run is refused.",
    ]


def test_a_row_from_before_rows_kept_hashes_counts_as_changed() -> None:
    last = LastRun(check_hash=None, wake_hash=None, config=ON)
    assert changed(last, {"tidy": HASH, "anything-new": HASH}, ON) == [
        "Its check tidy changed since it last ran.",
        "Its wake test anything-new changed since it last ran.",
    ]


def test_a_new_version_in_use_is_said_and_the_same_one_is_not() -> None:
    hashes: dict[str, str | None] = {"tidy": HASH, "anything-new": HASH}
    same = LastRun(check_hash=HASH, wake_hash=HASH, config=ON)
    assert changed(same, hashes, ON) == []
    assert changed(dataclasses.replace(same, config=None), hashes, ON) == [
        "The version in use changed since it last ran: its settings, rules,"
        " instructions or skills may differ."
    ]


def test_a_claims_job_with_no_wake_test_reads_no_file() -> None:
    plain = job("notes", every_minutes=60)
    last = LastRun(check_hash=None, wake_hash=None, config=ON)
    assert changed_since(plain, last, {}, ON) == ()


def lines(facts: ResumeFacts, outside: bool = False) -> list[tuple[str, str]]:
    found = dataclasses.replace(
        CHECKED, told=(ToldLine("Tidy my made-up folder."),), outside=outside
    )
    return [(line.text, line.source) for line in resume_lines(found, found, facts)]


def test_the_lines_say_what_runs_what_changed_and_what_runs_at_once() -> None:
    facts = changed_since(
        CHECKED, LastRun(HASH, HASH, ON), {"tidy": "2" * 64, "anything-new": HASH}, ON
    )
    found = ResumeFacts(
        paused_since=None,
        runs_at_once="2026-11-26T07:00:00.000Z",
        changed=facts,
        never_ran=False,
    )
    assert lines(found, outside=True) == [
        ("Turn tidy back on. Each run of it does this:", "harness"),
        ("Tidy my made-up folder.", "outside"),
        ("Its check tidy changed since it last ran.", "harness"),
        ("Its time 2026-11-26T07:00:00.000Z was missed and runs at once.", "harness"),
    ]


def test_with_nothing_changed_the_lines_say_so() -> None:
    quiet = ResumeFacts(changed=(), never_ran=False)
    assert lines(quiet)[1:] == [
        ("Tidy my made-up folder.", "you"),
        ("Nothing around it changed since it last ran.", "harness"),
        ("No missed time runs at once.", "harness"),
    ]
    fresh = ResumeFacts(changed=(), never_ran=True)
    assert lines(fresh)[2] == ("It has not run yet.", "harness")
