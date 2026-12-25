"""`checks add` and `checks plant --from`: what you are shown, and what a yes writes."""

import json
import os
from pathlib import Path

import pytest

from lamplighter.adapters.script_check import read_script, script_path
from lamplighter.app.check_parts import STOP_THE_SERVICE
from lamplighter.app.single_instance import lock_store
from lamplighter.ports import hidden_character
from tests.planted_kit import CASES, NAME, TOTAL, Planting, planting, put_case
from tests.test_checks_command import run


@pytest.fixture
def made(tmp_path: Path) -> Planting:
    return planting(tmp_path)


def put_cases(made: Planting, folder: str = "cases") -> Path:
    source = made.work / folder
    for case, (expect, total) in CASES.items():
        put_case(source / case, expect, total)
    return source


def test_a_script_is_shown_and_added_on_your_yes(made: Planting) -> None:
    (made.work / "total.sh").write_bytes(TOTAL)
    assert run(made.parts, "add", NAME, file="total.sh") == 0
    script = read_script(made.checks, NAME)
    assert not isinstance(script, str) and script.text == TOTAL.decode()
    assert made.out.getvalue() == (
        f"The script total.sh, to add as the check {NAME}:\n{TOTAL.decode()}\n"
        f"Add it as {NAME}? Type yes to go on, or anything else to stop.\n"
        f"Added the check {NAME}. Plant its cases before you trust it.\n"
    )
    # Only the script is in the checks folder: the new file was renamed.
    assert sorted(os.listdir(made.checks)) == [f"{NAME}.sh"]


@pytest.mark.parametrize("answer", ["no", "", "y", "Yes"])
def test_anything_but_yes_adds_nothing(made: Planting, answer: str) -> None:
    (made.work / "total.sh").write_bytes(TOTAL)
    made.answers[:] = [answer]
    assert run(made.parts, "add", NAME, file="total.sh") == 1
    assert made.errors.getvalue() == "Nothing was added.\n"
    assert not script_path(made.checks, NAME).exists()


def test_an_added_script_takes_the_place_of_the_one_before(made: Planting) -> None:
    made.put(b"echo before\n")
    (made.work / "total.sh").write_bytes(TOTAL)
    assert run(made.parts, "add", NAME, file="total.sh") == 0
    assert script_path(made.checks, NAME).read_bytes() == TOTAL


@pytest.mark.parametrize(
    ("text", "named"),
    [
        ("echo \x1b[2J\n", "U+001B at place 6"),
        ("echo made-up\r\n", "U+000D at place 13"),
        ("echo ‮made-up\n", "U+202E at place 6"),
        ("echo made​up\n", "U+200B at place 10"),
        ("echo \x85\n", "U+0085 at place 6"),
    ],
)
def test_a_script_with_a_character_that_hides_is_refused(
    made: Planting, text: str, named: str
) -> None:
    (made.work / "total.sh").write_text(text)
    assert run(made.parts, "add", NAME, file="total.sh") == 1
    assert made.errors.getvalue() == (
        f"total.sh holds the character {named}, so it is not added.\n"
    )
    assert made.out.getvalue() == ""


def test_tabs_newlines_and_letters_of_any_script_show_as_themselves() -> None:
    # An accent may be its own combining character, which shows.
    assert hidden_character("echo\t'he\u0301llo, 世界'\n") is None
    assert hidden_character("a\tb", allowed="") == "the character U+0009 at place 2"


@pytest.mark.parametrize(
    "character",
    [
        "\u2028",
        "\u2029",
        "\u034f",
        "\ufe0f",
        "\U000e0100",
        "\u3164",
        "\ue000",
        "\U000e0041",
        "\ufeff",
        "\u0378",
    ],
)
def test_each_kind_of_character_that_does_not_show_is_named(character: str) -> None:
    assert hidden_character(f"6{character}") == (
        f"the character U+{ord(character):04X} at place 2"
    )


def test_a_script_that_is_not_utf8_or_too_large_is_refused(made: Planting) -> None:
    (made.work / "odd.sh").write_bytes(b"echo \xff\n")
    (made.work / "large.sh").write_bytes(b"#" * 65_537)
    assert run(made.parts, "add", NAME, file="odd.sh") == 1
    assert run(made.parts, "add", NAME, file="large.sh") == 1
    assert made.errors.getvalue().splitlines() == [
        "odd.sh is not UTF-8 text.",
        "large.sh is over 65536 bytes, so nothing was copied.",
    ]


def test_a_script_through_a_link_or_outside_the_work_folder_is_refused(
    made: Planting,
) -> None:
    outside = made.root / "outside.sh"
    outside.write_bytes(TOTAL)
    (made.work / "linked.sh").symlink_to(outside)
    assert run(made.parts, "add", NAME, file="linked.sh") == 1
    assert run(made.parts, "add", NAME, file="../outside.sh") == 1
    assert run(made.parts, "add", NAME, file="missing.sh") == 1
    lines = made.errors.getvalue().splitlines()
    assert lines[0].startswith("The path linked.sh goes through a symbolic link")
    assert lines[1].startswith("The path ../outside.sh leaves the work folder.")
    assert lines[2] == "There is no file missing.sh in the work folder."
    assert not script_path(made.checks, NAME).exists()


def test_a_script_is_not_added_while_the_store_is_locked(made: Planting) -> None:
    (made.work / "total.sh").write_bytes(TOTAL)
    made.parts.store_dir.mkdir()
    held = lock_store(made.parts.store_dir)
    assert held is not None
    try:
        assert run(made.parts, "add", NAME, file="total.sh") == 1
    finally:
        os.close(held)
    assert made.errors.getvalue() == f"{STOP_THE_SERVICE}\n"
    assert made.out.getvalue() == ""


def test_cases_from_the_work_folder_are_shown_added_and_planted(
    made: Planting,
) -> None:
    made.put()
    put_cases(made)
    assert run(made.parts, "plant", NAME, source="cases") == 0
    planted = made.checks / f"{NAME}.planted"
    assert sorted(os.listdir(planted)) == sorted(CASES)
    assert (planted / "off-by-one" / "work" / "total.txt").read_text() == "7\n"
    out = made.out.getvalue()
    assert (
        "Case empty, which a right check finds wrong:\n"
        "  Reply: The total is in total.txt.\n"
        "  No changes.\n"
        "  Work folder: total.txt\n"
    ) in out
    assert "  Work folder: empty\n" in out
    assert f"Add these 7 cases to {NAME}.planted?" in out
    assert out.endswith("passed 2 of 2 right cases.\n")
    assert made.ledger_rows()[0]["kind"] == "planted"


def test_a_case_from_the_work_folder_shows_what_its_run_read(made: Planting) -> None:
    made.put()
    source = put_cases(made)
    read = {"tool": "mail__find", "worked": 2, "failed": 1}
    (source / "empty" / "reads.json").write_text(json.dumps([read]))
    assert run(made.parts, "plant", NAME, source="cases") == 0
    assert "  mail__find read: 2 worked, 1 failed\n" in made.out.getvalue()


def test_a_tool_of_the_reads_that_would_not_show_is_refused(made: Planting) -> None:
    made.put()
    source = put_cases(made)
    read = {"tool": "mail\u200b", "worked": 1, "failed": 0}
    (source / "empty" / "reads.json").write_text(json.dumps([read]))
    assert run(made.parts, "plant", NAME, source="cases") == 1
    assert "A tool in the reads of empty holds" in made.errors.getvalue()


@pytest.mark.parametrize(
    ("part", "text", "refused"),
    [
        (
            "reply.txt",
            "made-up\x1b[2J reply",
            "The reply of empty holds the character U+001B at place 8.",
        ),
        (
            "reply.txt",
            "total\u200b.txt",
            "The reply of empty holds the character U+200B at place 6.",
        ),
        (
            "changes.json",
            '[{"tool": "shell", "target": ".", "command": "make\\ntotal",'
            ' "happened": false, "is_error": true}]',
            "Change 1 of empty holds the character U+000A at place 5.",
        ),
    ],
)
def test_a_case_with_text_that_hides_is_refused(
    made: Planting, part: str, text: str, refused: str
) -> None:
    made.put()
    source = put_cases(made)
    (source / "empty" / part).write_text(text)
    assert run(made.parts, "plant", NAME, source="cases") == 1
    assert made.errors.getvalue() == f"{refused} Nothing was added.\n"
    assert made.out.getvalue() == ""


def test_a_file_name_with_a_line_break_is_refused(made: Planting) -> None:
    made.put()
    source = put_cases(made)
    (source / "empty" / "work" / "a\n  Work folder: made-up").write_text("")
    assert run(made.parts, "plant", NAME, source="cases") == 1
    assert made.errors.getvalue() == (
        "A name in cases holds the character U+000A at place 13. Nothing was added.\n"
    )
    assert not (made.checks / f"{NAME}.planted").exists()


def test_a_case_s_reply_lines_and_each_kind_of_change_are_shown(
    made: Planting,
) -> None:
    made.put()
    source = put_cases(made)
    (source / "empty" / "reply.txt").write_text("Made-up line one.\nCase two:\n")
    changes = [
        {"tool": "write_file", "target": "a.txt", "happened": True, "is_error": False},
        {"tool": "write_file", "target": "b.txt", "happened": False, "is_error": True},
        {"tool": "write_file", "target": "c.txt", "happened": None, "is_error": False},
    ]
    (source / "empty" / "changes.json").write_text(json.dumps(changes))
    assert run(made.parts, "plant", NAME, source="cases") == 0
    assert (
        "  Reply: Made-up line one.\n    Case two:\n    \n"
        "  write_file a.txt: happened\n"
        "  write_file b.txt: did not happen, with an error\n"
        "  write_file c.txt: not known to have happened\n"
    ) in made.out.getvalue()
    assert f"Added 7 cases to {NAME}.planted.\n" in made.out.getvalue()


def test_an_add_cut_short_refuses_every_plant_until_you_look(made: Planting) -> None:
    made.put()
    made.plant_cases()
    left = made.checks / f"{NAME}.planted" / ".from-made-up"
    left.mkdir()
    assert run(made.parts, "plant", NAME) == 1
    assert made.errors.getvalue() == (
        f"{left} is left from an add of cases that was cut short. Look at the"
        f" cases in {left.parent}, remove that folder, and plant again.\n"
    )


def test_cases_for_a_check_that_is_not_there_are_not_copied(made: Planting) -> None:
    put_cases(made)
    assert run(made.parts, "plant", NAME, source="cases") == 1
    assert made.errors.getvalue() == f"The check {NAME} is not there.\n"
    assert not (made.checks / f"{NAME}.planted").exists()


def test_cases_are_not_added_while_the_store_is_locked(made: Planting) -> None:
    made.put()
    put_cases(made)
    held = lock_store(made.parts.store_dir)
    assert held is not None
    try:
        assert run(made.parts, "plant", NAME, source="cases") == 1
    finally:
        os.close(held)
    assert made.errors.getvalue() == f"{STOP_THE_SERVICE}\n"
    assert not (made.checks / f"{NAME}.planted").exists()


def test_no_yes_leaves_the_planted_folder_as_it_was(made: Planting) -> None:
    made.put()
    put_cases(made)
    made.answers[:] = ["no"]
    assert run(made.parts, "plant", NAME, source="cases") == 1
    assert made.errors.getvalue() == "Nothing was added.\n"
    assert os.listdir(made.checks / f"{NAME}.planted") == []
    assert not (made.root / "bench" / "ledger.jsonl").exists()


@pytest.mark.parametrize("odd", ["link", "pipe"])
def test_a_link_or_a_pipe_anywhere_in_the_cases_copies_nothing(
    made: Planting, odd: str
) -> None:
    made.put()
    source = put_cases(made)
    inner = source / "off-by-one" / "work" / "odd"
    if odd == "link":
        # To a file that is there, so a walk that followed it would read it.
        (made.root / "outside.txt").write_text("made-up text outside")
        inner.symlink_to(made.root / "outside.txt")
    else:
        os.mkfifo(inner)
    assert run(made.parts, "plant", NAME, source="cases") == 1
    assert made.errors.getvalue() == (
        "cases/off-by-one/work/odd is not a file or a folder, so nothing was copied.\n"
    )
    assert not (made.checks / f"{NAME}.planted").exists()
    assert made.out.getvalue() == ""


def test_a_case_planted_already_refuses_them_all(made: Planting) -> None:
    made.put()
    put_cases(made)
    put_case(made.checks / f"{NAME}.planted" / "empty", "wrong", "")
    assert run(made.parts, "plant", NAME, source="cases") == 1
    assert made.errors.getvalue() == "Planted already: empty. Nothing was added.\n"
    assert os.listdir(made.checks / f"{NAME}.planted") == ["empty"]


def test_a_case_that_cannot_be_read_is_named_by_the_folder_you_gave(
    made: Planting,
) -> None:
    made.put()
    source = put_cases(made)
    (source / "empty" / "expect").write_text("maybe\n")
    assert run(made.parts, "plant", NAME, source="cases") == 1
    assert made.errors.getvalue() == (
        "cases/empty/expect must hold wrong or right, and a newline.\n"
    )
    assert os.listdir(made.checks / f"{NAME}.planted") == []


def test_a_folder_with_no_cases_is_refused(made: Planting) -> None:
    made.put()
    (made.work / "cases").mkdir()
    assert run(made.parts, "plant", NAME, source="cases") == 1
    assert made.errors.getvalue() == "cases holds no cases. Nothing was added.\n"


def test_a_folder_that_is_not_there_is_refused(made: Planting) -> None:
    made.put()
    assert run(made.parts, "plant", NAME, source="cases") == 1
    assert made.errors.getvalue() == ("There is no folder cases in the work folder.\n")
