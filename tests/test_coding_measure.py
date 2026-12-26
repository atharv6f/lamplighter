"""The parts of the coding measurements that need no Mac, no wall and no remote."""

import subprocess
import sys
import time
import tomllib
import uuid
from pathlib import Path

from lamplighter.ports import LinesSeen, TestEnd, TestReport
from scripts.measure.coding_chat import REPLY_S
from scripts.measure.coding_push import (
    UNPUSHED_SUBJECT,
    ProcessWatch,
    Tried,
    files_holding,
    helper_answer,
    judged_refusal,
)
from scripts.measure.coding_settings import (
    RUN_SECONDS,
    TEST_COMMAND,
    TEST_SECONDS,
    code_table,
    with_longer_runs,
)
from scripts.measure.coding_tests_wall import (
    failed_ids,
    judged_recorder,
    judged_wall_run,
    last_line,
    passed_count,
)
from scripts.measure.own_settings import own_settings

SUMMARY = """\
........F.....E.....                                   [100%]
ERROR    lamplighter.app.service:service.py:80 The tools cannot start
=========================== short test summary info ============================
FAILED tests/test_made_up.py::test_one - AssertionError: assert 1 == 2
FAILED tests/sim/test_made_up.py::test_two[case-a]
ERROR tests/test_made_up.py::test_three - OSError: made-up
2 failed, 15 passed, 1 error in 3.21s
"""


def report(
    output: str, ms: int, ended: TestEnd = "exited", seen: int | None = None
) -> TestReport:
    files = (
        None
        if seen is None
        else tuple(LinesSeen(f"src/f{n}.py", (1,), (1,)) for n in range(seen))
    )
    return TestReport(ended, 1, output, files, ms)


def test_the_failed_ids_are_read_from_the_summary_and_not_from_log_lines() -> None:
    assert failed_ids(SUMMARY) == {
        "tests/test_made_up.py::test_one",
        "tests/sim/test_made_up.py::test_two[case-a]",
        "tests/test_made_up.py::test_three",
    }


def test_the_last_line_is_pytest_s_counts() -> None:
    assert last_line(SUMMARY + "\n\n") == "2 failed, 15 passed, 1 error in 3.21s"
    assert passed_count(SUMMARY) == 15
    assert passed_count("The tests were stopped.") is None


def test_a_wall_run_like_the_run_outside_holds() -> None:
    assert judged_wall_run((), report(SUMMARY, 1000), SUMMARY) == 0


def test_a_wall_run_failing_a_test_that_passed_outside_fails() -> None:
    outside = SUMMARY.replace("FAILED tests/test_made_up.py::test_one", "")
    assert judged_wall_run((), report(SUMMARY, 1000), outside) == 1


def test_a_wall_run_passing_fewer_tests_than_outside_fails() -> None:
    skipped = SUMMARY.replace("15 passed", "14 passed, 1 skipped")
    assert judged_wall_run((), report(skipped, 1000), SUMMARY) == 1


def test_a_wall_run_that_did_not_exit_fails() -> None:
    cut = "........ [ 40%]\nThe tests were stopped.\n"
    assert judged_wall_run((), report(SUMMARY, 1000, "stopped"), SUMMARY) == 1
    assert judged_wall_run((), report(cut, 1000), SUMMARY) == 1


def test_the_recorder_must_watch_files_and_add_under_a_quarter() -> None:
    plain = ((), report("", 1000))
    assert judged_recorder([plain, (("src",), report("", 1249, seen=3))]) == 0
    assert judged_recorder([plain, (("src",), report("", 1250, seen=3))]) == 1
    assert judged_recorder([plain, (("src",), report("", 1100))]) == 1
    assert judged_recorder([plain, (("src",), report("", 900, "stopped", 3))]) == 1
    assert judged_recorder([plain]) == 1


def test_a_refused_plan_naming_the_local_commit_holds() -> None:
    said = f'The copy\'s base holds 1 commit(s) ... "{UNPUSHED_SUBJECT}" by Made Up'
    assert judged_refusal(Tried("a" * 40, said, "")) == 0
    assert judged_refusal(Tried("a" * 40, said, "b" * 40)) == 1
    assert judged_refusal(Tried("a" * 40, "planned: somewhere", "")) == 1


def test_the_code_table_names_this_checkout_and_the_suite_s_command() -> None:
    table = tomllib.loads(
        code_table(Path("/made-up/copies"), "Made Up <m@example.com>")
    )
    (repo,) = table["code"]["repos"]
    assert table["code"]["author"] == "Made Up <m@example.com>"
    assert repo["path"] == str(Path(__file__).parents[1].resolve())
    assert tuple(repo["test_command"]) == TEST_COMMAND
    assert repo["loopback"] and repo["record"] == ["src"]
    assert repo["remote"].startswith("https://github.com/")


def test_a_code_table_with_no_author_has_no_remote() -> None:
    table = tomllib.loads(code_table(Path("/made-up/copies"), None))
    (repo,) = table["code"]["repos"]
    assert "author" not in table["code"] and "remote" not in repo


def test_the_sign_in_helper_answers_github_com_alone() -> None:
    assert "password=made-up-token" in helper_answer("https", "github.com")
    assert helper_answer("http", "github.com") == ""
    for host in ("gist.github.com", "example.com", "github.com.example.com"):
        assert helper_answer("https", host) == ""


def test_files_holding_a_text_are_found(tmp_path: Path) -> None:
    (tmp_path / "deep").mkdir()
    (tmp_path / "deep" / "log.txt").write_text("a made-up-secret-value here")
    (tmp_path / "clean.txt").write_text("nothing")
    found = files_holding(tmp_path, ("made-up-secret-value",))
    assert found == [str(tmp_path / "deep" / "log.txt")]


def test_the_process_watch_sees_a_text_in_a_process_s_arguments() -> None:
    # A marker of its own, so no other process on the machine can hold it.
    marker = f"made-up-marker-{uuid.uuid4().hex}"
    sleeper = [sys.executable, "-c", "import time; time.sleep(2)", marker]
    child = subprocess.Popen(sleeper)
    try:
        with ProcessWatch((marker,)) as watch:
            child.wait()
            # Reads go on after the process is gone: one sighting must stay.
            time.sleep(0.5)
    finally:
        child.kill()
    assert watch.samples > 0 and watch.seen


def test_the_process_watch_sees_nothing_when_no_process_holds_the_text() -> None:
    with ProcessWatch((f"made-up-text-{uuid.uuid4().hex}",)) as watch:
        subprocess.run([sys.executable, "-c", "pass"], check=True)
    assert watch.samples > 0 and not watch.seen


def test_the_suite_runs_a_worker_a_core_within_the_cap() -> None:
    table = tomllib.loads(code_table(Path("/made-up/copies"), None))
    (repo,) = table["code"]["repos"]
    command = repo["test_command"]
    assert command[command.index("-n") + 1] == "auto"
    assert command[command.index("--dist") + 1] == "worksteal"
    assert repo["test_seconds"] == TEST_SECONDS == 3_600


def test_a_coding_run_may_outlast_the_suite_s_cap(tmp_path: Path) -> None:
    text = with_longer_runs(own_settings(tmp_path).settings.read_text())
    service = tomllib.loads(text)["service"]
    assert service["run_seconds"] == RUN_SECONDS > TEST_SECONDS


def test_a_reply_waits_for_a_review_s_preparation_and_its_run() -> None:
    assert REPLY_S > TEST_SECONDS + RUN_SECONDS
