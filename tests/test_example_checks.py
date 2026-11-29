"""The example checks, added and planted from the work folder as their README says."""

import shutil
from pathlib import Path

import pytest

from lamplighter.app.hidden_text import hidden_character
from tests.planted_kit import planting
from tests.test_checks_command import run

EXAMPLES = Path(__file__).parents[1] / "examples" / "checks"


@pytest.mark.parametrize(
    ("name", "label"), [("csv-total", "verifies"), ("notes-summary", "necessary_only")]
)
def test_each_example_catches_every_wrong_case_and_passes_every_right_one(
    tmp_path: Path, name: str, label: str
) -> None:
    made = planting(tmp_path)
    shutil.copytree(EXAMPLES, made.work / "example-checks")
    made.answers[:] = ["yes", "yes"]
    assert run(made.parts, "add", name, file=f"example-checks/{name}.sh") == 0
    planted = f"example-checks/{name}.planted"
    assert run(made.parts, "plant", name, source=planted) == 0, made.errors.getvalue()
    assert made.out.getvalue().endswith("passed 2 of 2 right cases.\n")
    assert "caught 5 of 5 wrong cases" in made.out.getvalue()
    body = made.ledger_rows()[0]["body"]
    assert body["label"] == label


def test_no_example_holds_a_character_that_does_not_show() -> None:
    for path in sorted(EXAMPLES.rglob("*")):
        if path.is_file():
            assert hidden_character(path.read_text("utf-8")) is None, path


def test_no_example_check_uses_a_here_document() -> None:
    for script in EXAMPLES.glob("*.sh"):
        assert "<<" not in script.read_text("utf-8"), script
