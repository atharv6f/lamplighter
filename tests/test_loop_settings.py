"""The `[loop]` table: its limits, the wait's switch, and a change written back."""

import tomllib
from pathlib import Path

import pytest

from lamplighter.app.loop_settings import (
    LoopSettings,
    read_loop_settings,
    wait_is_on,
    with_loop_settings,
)
from lamplighter.ports import Failure

TEXT = """[store]
dir = "~/made-up-store"

# What the loop may use.
[loop]
month_dollars = 40
held_out_uses_per_month = 4

[code]
git = "/usr/bin/git"
"""


def read(tmp_path: Path, text: str) -> LoopSettings | str:
    path = tmp_path / "settings.toml"
    path.write_text(text)
    return read_loop_settings(path)


def test_a_table_with_only_the_limits_has_the_rest_off(tmp_path: Path) -> None:
    assert read(tmp_path, TEXT) == LoopSettings(
        month_dollars=40,
        held_out_uses_per_month=4,
        machine_hours=None,
        wait=False,
    )


def test_each_new_key_is_read(tmp_path: Path) -> None:
    text = TEXT.replace(
        "held_out_uses_per_month = 4\n",
        "held_out_uses_per_month = 4\nmachine_hours = 12\nwait = true\n",
    )
    assert read(tmp_path, text) == LoopSettings(40, 4, 12, True)


@pytest.mark.parametrize(
    ("line", "says"),
    [
        ("wiat = true", "keys it does not know: wiat"),
        ("wait = 1", "cannot be read"),
        ("machine_hours = 0", "loop.machine_hours must be 1 or more"),
        ("machine_hours = 2.5", "cannot be read"),
    ],
)
def test_a_key_that_does_not_fit_is_said(tmp_path: Path, line: str, says: str) -> None:
    text = TEXT.replace(
        "held_out_uses_per_month = 4\n", f"held_out_uses_per_month = 4\n{line}\n"
    )
    said = read(tmp_path, text)
    assert isinstance(said, str) and says in said


def test_a_needed_limit_left_out_is_said(tmp_path: Path) -> None:
    said = read(tmp_path, TEXT.replace("month_dollars = 40\n", ""))
    assert isinstance(said, str) and "it needs month_dollars" in said


def test_a_change_sets_only_the_loop_table(tmp_path: Path) -> None:
    changed = with_loop_settings(TEXT, LoopSettings(30, 4, 10, True))
    assert isinstance(changed, str)
    assert changed.startswith(TEXT[: TEXT.index("month_dollars")])
    assert changed.endswith('[code]\ngit = "/usr/bin/git"\n')
    assert tomllib.loads(changed)["loop"] == {
        "month_dollars": 30,
        "held_out_uses_per_month": 4,
        "machine_hours": 10,
        "wait": True,
    }
    assert read(tmp_path, changed) == LoopSettings(30, 4, 10, True)


def test_a_switch_turned_off_keeps_its_line_and_no_limit_takes_the_key_out() -> None:
    on = with_loop_settings(TEXT, LoopSettings(40, 4, 10, True))
    assert isinstance(on, str)
    off = with_loop_settings(on, LoopSettings(40, 4, None, False))
    assert isinstance(off, str)
    assert tomllib.loads(off)["loop"] == {
        "month_dollars": 40,
        "held_out_uses_per_month": 4,
        "wait": False,
    }


def test_settings_that_change_nothing_write_the_same_text() -> None:
    assert with_loop_settings(TEXT, LoopSettings(40, 4)) == TEXT


def test_a_file_that_does_not_read_is_refused() -> None:
    refused = with_loop_settings("[loop\n", LoopSettings(40, 4))
    assert isinstance(refused, Failure) and refused.kind == "invalid_input"


def test_the_wait_is_on_only_when_the_table_reads_and_says_so(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    table = "[loop]\nmonth_dollars = 40\nheld_out_uses_per_month = 4\n"
    path.write_text(table + "wait = true\n")
    assert wait_is_on(path)
    path.write_text(table)
    assert not wait_is_on(path)
    path.write_text(table + "wait = true\nmade_up = 1\n")
    assert not wait_is_on(path)
    assert not wait_is_on(tmp_path / "gone.toml")
    assert not wait_is_on(None)
