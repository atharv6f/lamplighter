"""`lamplighter checks`: list the checks, show one, and plant its cases."""

import argparse
import asyncio
import dataclasses
import hashlib
import json
import os
from pathlib import Path

import pytest

from lamplighter.adapters import FakeExecutor
from lamplighter.adapters.script_check import (
    ScriptCheck,
    measured_counts,
    measured_path,
)
from lamplighter.app.check_parts import STOP_THE_SERVICE, CheckParts
from lamplighter.app.checks import checks_command
from lamplighter.app.single_instance import lock_store
from lamplighter.ports import Check, Executor, Failure
from tests.planted_kit import CASES, NAME, TOTAL, Planting, planting, put_case

HASH = hashlib.sha256(TOTAL).hexdigest()


@pytest.fixture
def ready(tmp_path: Path) -> Planting:
    made = planting(tmp_path)
    made.put()
    made.plant_cases()
    return made


def run(
    parts: CheckParts,
    action: str,
    name: str | None = None,
    file: str | None = None,
    source: str | None = None,
) -> int:
    args = argparse.Namespace(action=action, name=name, file=file, source=source)
    return asyncio.run(checks_command(parts, args))


def test_a_plant_runs_every_case_and_writes_the_row_and_the_counts(
    ready: Planting,
) -> None:
    assert run(ready.parts, "plant", NAME) == 0
    assert ready.out.getvalue() == (
        f"{NAME} (hash {HASH[:12]}): caught 5 of 5 wrong cases,"
        " Wilson 95% 56.6% to 100.0%; passed 2 of 2 right cases.\n"
    )
    [row] = ready.ledger_rows()
    assert (row["kind"], row["experiment"], row["config_ids"]) == ("planted", "", [])
    assert row["at"] == "2026-11-26T07:35:12.345Z"
    body = row["body"]
    assert (body["check"], body["check_hash"], body["label"]) == (
        NAME,
        HASH,
        "verifies",
    )
    assert [case["case"] for case in body["cases"]] == sorted(CASES)
    assert {case["case"]: case["outcome"] for case in body["cases"]} == {
        case: "fail" if expect == "wrong" else "pass"
        for case, (expect, _) in CASES.items()
    }
    counts = measured_counts(measured_path(ready.checks, NAME), HASH)
    assert counts is not None
    assert (counts.wrong, counts.caught, counts.right, counts.passed) == (5, 5, 2, 2)
    saved = json.loads(measured_path(ready.checks, NAME).read_text())
    assert saved["row_id"] == row["row_id"]


def test_each_case_runs_on_a_copy_of_its_work_folder_removed_after(
    ready: Planting,
) -> None:
    assert run(ready.parts, "plant", NAME) == 0
    for case in CASES:
        work = ready.checks / f"{NAME}.planted" / case / "work"
        assert not (work / "left-by-the-check").exists()
    # Each copy, and each check's own scratch folder, is gone.
    assert os.listdir(ready.parts.scratch_dir) == []


def test_a_wrong_case_passed_and_a_right_case_failed_are_both_missed(
    tmp_path: Path,
) -> None:
    made = planting(tmp_path)
    made.put()
    made.plant_cases(
        {**CASES, "off-by-one": ("wrong", "6"), "right-again": ("right", "5")}
    )
    assert run(made.parts, "plant", NAME) == 0
    assert made.out.getvalue().splitlines() == [
        f"{NAME} (hash {HASH[:12]}): caught 4 of 5 wrong cases,"
        " Wilson 95% 37.6% to 96.4%; passed 1 of 2 right cases.",
        "Missed: off-by-one, right-again",
    ]
    counts = measured_counts(measured_path(made.checks, NAME), HASH)
    assert counts is not None and (counts.caught, counts.passed) == (4, 1)


def test_an_unknown_verdict_is_a_miss(tmp_path: Path) -> None:
    made = planting(tmp_path)
    # Exit 0 with no output is unknown, for a right case as for a wrong one.
    made.put(b"#!/bin/bash\ntest -s total.txt || { echo no total; exit 1; }\n")
    made.plant_cases()
    assert run(made.parts, "plant", NAME) == 0
    body = made.ledger_rows()[0]["body"]
    outcomes = {case["case"]: case["outcome"] for case in body["cases"]}
    assert outcomes["missing"] == "fail"
    assert (outcomes["off-by-one"], outcomes["right-total"]) == ("unknown", "unknown")
    assert (body["caught"], body["passed"], body["label"]) == (1, 0, "necessary_only")


@pytest.mark.parametrize(
    ("left_out", "counts"),
    [(["off-by-one"], "4 and 2"), (["right-total"], "5 and 1")],
)
def test_too_few_cases_of_either_kind_are_refused_before_anything_runs(
    tmp_path: Path, left_out: list[str], counts: str
) -> None:
    made = planting(tmp_path)
    made.put()
    made.plant_cases({k: v for k, v in CASES.items() if k not in left_out})
    assert run(made.parts, "plant", NAME) == 1
    assert made.errors.getvalue() == (
        f"A check needs at least 5 wrong cases and 2 right ones. {NAME} has {counts}.\n"
    )
    assert not (made.root / "bench" / "ledger.jsonl").exists()
    assert not made.parts.scratch_dir.exists()


def test_a_check_with_no_planted_folder_has_no_cases(tmp_path: Path) -> None:
    made = planting(tmp_path)
    made.put()
    assert run(made.parts, "plant", NAME) == 1
    assert made.errors.getvalue().endswith(f"{NAME} has 0 and 0.\n")


def test_a_plant_is_refused_while_the_store_is_locked(ready: Planting) -> None:
    held = lock_store(ready.parts.store_dir)
    assert held is not None
    try:
        assert run(ready.parts, "plant", NAME) == 1
    finally:
        os.close(held)
    assert ready.errors.getvalue() == f"{STOP_THE_SERVICE}\n"
    assert not (ready.root / "bench" / "ledger.jsonl").exists()
    assert not measured_path(ready.checks, NAME).exists()


def test_a_plant_lets_go_of_the_lock_when_it_is_done(ready: Planting) -> None:
    assert run(ready.parts, "plant", NAME) == 0
    held = lock_store(ready.parts.store_dir)
    assert held is not None
    os.close(held)


def test_a_case_that_cannot_be_read_refuses_the_plant(ready: Planting) -> None:
    (ready.checks / f"{NAME}.planted" / "empty" / "expect").write_text("maybe\n")
    assert run(ready.parts, "plant", NAME) == 1
    assert ready.errors.getvalue() == (
        f"{ready.checks / f'{NAME}.planted' / 'empty' / 'expect'}"
        " must hold wrong or right, and a newline.\n"
    )


def test_a_case_whose_work_folder_cannot_be_copied_refuses_the_plant(
    ready: Planting,
) -> None:
    work = ready.checks / f"{NAME}.planted" / "empty" / "work"
    os.mkfifo(work / "a-pipe")
    assert run(ready.parts, "plant", NAME) == 1
    assert ready.errors.getvalue().startswith("The case empty could not be copied: ")
    assert not (ready.root / "bench" / "ledger.jsonl").exists()
    assert os.listdir(ready.parts.scratch_dir) == []


def test_a_row_the_ledger_refuses_leaves_the_measured_file_as_it_was(
    ready: Planting,
) -> None:
    (ready.root / "bench" / "ledger.jsonl").mkdir()
    assert run(ready.parts, "plant", NAME) == 1
    assert ready.errors.getvalue() != ""
    assert not measured_path(ready.checks, NAME).exists()


def test_a_plant_of_a_check_that_is_not_there_is_refused(tmp_path: Path) -> None:
    made = planting(tmp_path)
    assert run(made.parts, "plant", NAME) == 1
    assert made.errors.getvalue() == f"The check {NAME} is not there.\n"


@pytest.mark.parametrize("action", ["show", "plant"])
def test_a_name_that_is_not_a_checks_is_refused_and_shown_escaped(
    tmp_path: Path, action: str
) -> None:
    made = planting(tmp_path)
    assert run(made.parts, action, "../made\x1bup") == 1
    assert made.errors.getvalue() == (
        "../made\\x1bup is not a check's name: 1 to 40 of a-z, 0-9 and -.\n"
    )


def test_the_list_names_each_check_its_label_and_its_counts(ready: Planting) -> None:
    ready.put(b"#!/bin/bash\necho fine\n", "made-up-other")
    run(ready.parts, "plant", NAME)
    ready.out.truncate(0)
    ready.out.seek(0)
    other = hashlib.sha256(b"#!/bin/bash\necho fine\n").hexdigest()
    assert run(ready.parts, "list") == 0
    assert ready.out.getvalue().splitlines() == [
        f"made-up-other (hash {other[:12]}, labelled necessary_only): not measured",
        f"{NAME} (hash {HASH[:12]}, labelled verifies): caught 5 of 5 wrong"
        " cases, Wilson 95% 56.6% to 100.0%; passed 2 of 2 right cases.",
    ]


def test_counts_for_other_bytes_are_not_listed(ready: Planting) -> None:
    run(ready.parts, "plant", NAME)
    ready.put(TOTAL + b"# made-up edit\n")
    ready.out.truncate(0)
    ready.out.seek(0)
    assert run(ready.parts, "list") == 0
    assert ready.out.getvalue().endswith(": not measured\n")


def test_the_list_leaves_out_a_file_misnamed_and_says_why(tmp_path: Path) -> None:
    made = planting(tmp_path)
    made.put(name="Made Up")
    made.put(b"\xff\xfe", "made-up-bytes")
    assert run(made.parts, "list") == 0
    assert made.out.getvalue().splitlines() == [
        f"{made.checks / 'Made Up.sh'} is left out: a check's name is 1 to 40"
        " of a-z, 0-9 and -.",
        "The check made-up-bytes is not UTF-8 text.",
    ]


def test_a_store_with_no_checks_folder_lists_none(tmp_path: Path) -> None:
    made = planting(tmp_path)
    assert run(made.parts, "list") == 0
    assert made.out.getvalue() == f"No checks in {made.checks}.\n"


def test_show_prints_the_script_with_its_control_characters_escaped(
    tmp_path: Path,
) -> None:
    made = planting(tmp_path)
    made.put(b"#!/bin/bash\necho \x1b[2Jmade-up\xe2\x80\xae\n")
    assert run(made.parts, "show", NAME) == 0
    assert made.out.getvalue() == "#!/bin/bash\necho \\x1b[2Jmade-up\\u202e\n\n"


def test_a_planted_case_holds_the_reply_and_the_changes(tmp_path: Path) -> None:
    made = planting(tmp_path)
    made.put(
        b"#!/bin/bash\n# reads: reply\n"
        b'printf "%s" "$1" | grep -q \'"reply":"made-up reply"\' || exit 1\n'
        b'printf "%s" "$1" | grep -q \'"command":"make total"\' || exit 1\n'
        b"echo both there\n"
    )
    folder = made.plant_cases({k: v for k, v in CASES.items() if v[0] == "wrong"})
    for case in ("right-total", "right-again"):
        put_case(folder / case, "right", "6", reply="made-up reply")
        changes = [
            {
                "tool": "shell",
                "target": ".",
                "command": "make total",
                "happened": True,
                "is_error": False,
            }
        ]
        (folder / case / "changes.json").write_text(json.dumps(changes))
    assert run(made.parts, "plant", NAME) == 0
    assert "passed 2 of 2 right cases." in made.out.getvalue()


def test_a_case_whose_check_never_ran_refuses_the_plant_and_writes_nothing(
    ready: Planting,
) -> None:
    down = Failure("unavailable", "none", "The wall is down.", "made-up")

    def wall(work: str, own: str) -> tuple[Executor, dict[str, str]]:
        return FakeExecutor(Path(work), lambda command: down), {}

    def check_in(work: str) -> Check:
        return ScriptCheck(
            str(ready.checks), work, str(ready.parts.scratch_dir), wall, ready.parts.ids
        )

    parts = dataclasses.replace(ready.parts, check_in=check_in)
    assert run(parts, "plant", NAME) == 1
    assert ready.errors.getvalue() == (
        "The case empty was not judged: The check could not run: The wall is down.\n"
    )
    assert not (ready.root / "bench" / "ledger.jsonl").exists()
    assert not measured_path(ready.checks, NAME).exists()


def test_a_check_changed_while_its_cases_run_refuses_the_plant(
    ready: Planting,
) -> None:
    first = ready.parts.check_in

    def check_in(work: str) -> Check:
        ready.put(TOTAL + b"# made-up edit\n")
        return first(work)

    parts = dataclasses.replace(ready.parts, check_in=check_in)
    assert run(parts, "plant", NAME) == 1
    assert ready.errors.getvalue() == (
        "The case empty was not judged: The check changed after this"
        " occurrence was claimed.\n"
    )
    assert not (ready.root / "bench" / "ledger.jsonl").exists()


def test_a_link_in_a_case_s_work_folder_is_copied_as_a_link(ready: Planting) -> None:
    outside = ready.root / "outside.txt"
    outside.write_text("made-up text outside the case")
    for case in CASES:
        (ready.checks / f"{NAME}.planted" / case / "work" / "outside").symlink_to(
            outside
        )
    ready.put(
        b"#!/bin/bash\n[ -L outside ] || { echo copied; exit 0; }\necho kept; exit 1\n"
    )
    assert run(ready.parts, "plant", NAME) == 0
    body = ready.ledger_rows()[0]["body"]
    assert (body["caught"], body["passed"]) == (5, 0)


def test_counts_that_cannot_be_written_are_said_after_the_row_is_in(
    ready: Planting,
) -> None:
    measured_path(ready.checks, NAME).mkdir()
    assert run(ready.parts, "plant", NAME) == 1
    [row] = ready.ledger_rows()
    assert ready.errors.getvalue().startswith(
        f"The ledger has row {row['row_id']}, but the measured file could not"
        " be written: "
    )
    assert ready.errors.getvalue().endswith(" Plant the check again.\n")
