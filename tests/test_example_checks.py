"""The example checks, added and planted from the work folder as their README says."""

import shutil
import subprocess
from pathlib import Path

import pytest

from lamplighter.adapters.script_check.input import check_input
from lamplighter.app.planted_cases import read_cases
from lamplighter.app.unseen_character import unseen_character
from tests.planted_kit import planting
from tests.test_checks_command import run

EXAMPLES = Path(__file__).parents[1] / "examples" / "checks"
SALES_HEADER = "region,units,price\n"
# Rows of data/sales.csv that are not plain whole numbers, so the total
# check cannot say what the right total is.
NOT_PLAIN = [
    "north,1.5,30\nsouth,1,25\n",
    "north,abc,30\nsouth,7,25\n",
    '"north",12,30\nsouth,7,25\n',
    "north,12\n",
    "north,1234567890,30\n",
    "north,1,1\n" * 100_001,
]


def example_cases() -> list[tuple[str, str, str]]:
    """Give each case of each example: its check, its name, and its expect."""
    found: list[tuple[str, str, str]] = []
    for script in sorted(EXAMPLES.glob("*.sh")):
        cases = read_cases(EXAMPLES / f"{script.stem}.planted")
        assert not isinstance(cases, str), cases
        found.extend((script.stem, case.name, case.expect) for case in cases)
    return found


def input_of(check: str, case: str) -> str:
    """Give the one argument the check gets for the case, as a plant gives it."""
    cases = read_cases(EXAMPLES / f"{check}.planted")
    assert not isinstance(cases, str), cases
    (found,) = [each for each in cases if each.name == case]
    return check_input(found.result, reads_reply=False)


def not_plain_work(work: Path, rows: str) -> None:
    """Write a work folder whose sales data the total check cannot add up."""
    (work / "data").mkdir()
    (work / "report").mkdir()
    (work / "data" / "sales.csv").write_text(SALES_HEADER + rows)
    (work / "report" / "total.txt").write_text("2\n")


@pytest.mark.parametrize(
    ("name", "label", "wrong", "right"),
    [("csv-total", "verifies", 8, 4), ("notes-summary", "necessary_only", 10, 5)],
)
def test_each_example_catches_every_wrong_case_and_passes_every_right_one(
    tmp_path: Path, name: str, label: str, wrong: int, right: int
) -> None:
    made = planting(tmp_path)
    shutil.copytree(EXAMPLES, made.work / "example-checks")
    made.answers[:] = ["yes", "yes"]
    assert run(made.parts, "add", name, file=f"example-checks/{name}.sh") == 0
    planted = f"example-checks/{name}.planted"
    assert run(made.parts, "plant", name, source=planted) == 0, made.errors.getvalue()
    shown = made.out.getvalue()
    assert f"caught {wrong} of {wrong} wrong cases" in shown
    assert shown.endswith(f"passed {right} of {right} right cases.\n")
    assert made.ledger_rows()[0]["body"]["label"] == label


@pytest.mark.parametrize("rows", NOT_PLAIN, ids=range(len(NOT_PLAIN)))
def test_the_total_check_cannot_tell_for_data_that_is_not_plain_whole_numbers(
    tmp_path: Path, rows: str
) -> None:
    # Exit 2 is unknown: neither a pass nor a fail can be claimed.
    not_plain_work(tmp_path, rows)
    script = (EXAMPLES / "csv-total.sh").read_text()
    ran = subprocess.run(
        ["/bin/bash", "-c", script, "check", '{"changes":[]}'],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert ran.returncode == 2, ran.stdout
    assert ran.stdout.startswith("data/sales.csv cannot be added up: ")


def test_no_example_holds_a_character_that_does_not_show_where_it_is_shown() -> None:
    # A case's work folder is copied as it is and never shown, and two of
    # them hold Windows line ends on purpose.
    for path in sorted(EXAMPLES.rglob("*")):
        if path.is_file() and "work" not in path.relative_to(EXAMPLES).parts:
            assert unseen_character(path.read_text("utf-8")) is None, path


def test_no_example_check_uses_a_here_document() -> None:
    for script in EXAMPLES.glob("*.sh"):
        assert "<<" not in script.read_text("utf-8"), script
