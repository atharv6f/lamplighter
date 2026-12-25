"""A check's strength: its label, and what its planted cases of this hash measured."""

import asyncio
import json
from pathlib import Path

import pytest

from lamplighter.adapters.script_check.measured import (
    measured_of,
    measured_path,
    strength_of,
)
from lamplighter.ports import Failure, JsonObject, Measured, Strength
from tests.script_check_kit import folders_in, ref_of, result_of

HASH = "a" * 64
CLEAN: JsonObject = {
    "v": 1,
    "check_hash": HASH,
    "wrong": 5,
    "caught": 5,
    "right": 2,
    "passed": 2,
    "row_id": "row-1",
}
TOO_STRICT: tuple[Strength, Measured] = ("necessary_only", "too_strict")


def measured(tmp_path: Path, written: object, check_hash: str = HASH) -> Measured:
    path = tmp_path / "made-up.measured.json"
    path.write_text(json.dumps(written))
    return measured_of(path, check_hash)


@pytest.mark.parametrize(
    ("label", "counts", "strength", "measured_as"),
    [
        ("verifies", CLEAN, "verifies", "clean"),
        ("verifies", {**CLEAN, "caught": 4}, "necessary_only", "missed"),
        ("verifies", None, "necessary_only", "none"),
        ("necessary_only", CLEAN, "necessary_only", "clean"),
        ("necessary_only", {**CLEAN, "passed": 1}, "necessary_only", "too_strict"),
        (
            "verifies",
            {**CLEAN, "caught": 4, "passed": 1},
            "necessary_only",
            "too_strict",
        ),
        ("necessary_only", None, "necessary_only", "none"),
    ],
)
def test_each_row_of_the_strength_table(
    tmp_path: Path,
    label: Strength,
    counts: JsonObject | None,
    strength: Strength,
    measured_as: Measured,
) -> None:
    found = measured_of(tmp_path / "missing.json", HASH)
    if counts is not None:
        found = measured(tmp_path, counts)
    assert (strength_of(label, found), found) == (strength, measured_as)


def test_counts_for_another_hash_say_nothing(tmp_path: Path) -> None:
    assert measured(tmp_path, CLEAN, "b" * 64) == "none"


@pytest.mark.parametrize(
    "written",
    [
        {**CLEAN, "v": 2},
        {**CLEAN, "v": True},
        {**CLEAN, "wrong": 4, "caught": 4},
        {**CLEAN, "right": 1, "passed": 1},
        {**CLEAN, "caught": 6},
        {**CLEAN, "passed": True},
        {**CLEAN, "caught": 5.0},
        {**CLEAN, "caught": -1},
        {**CLEAN, "row_id": ""},
        {**CLEAN, "row_id": 7},
        {**CLEAN, "extra": 1},
        {key: value for key, value in CLEAN.items() if key != "row_id"},
        [CLEAN],
        "clean",
    ],
)
def test_a_file_not_of_the_one_shape_counts_as_missing(
    tmp_path: Path, written: object
) -> None:
    assert measured(tmp_path, written) == "none"


def test_a_file_that_is_not_json_too_large_or_too_deep_counts_as_missing(
    tmp_path: Path,
) -> None:
    path = tmp_path / "made-up.measured.json"
    for data in (
        b"\xff",
        b"{",
        b"[" * 2_000 + b"]" * 2_000,
        json.dumps({**CLEAN, "row_id": "r" * 4_096}).encode(),
    ):
        path.write_bytes(data)
        assert measured_of(path, HASH) == "none"


def test_a_verdict_takes_its_strength_from_the_measured_file_not_the_label(
    tmp_path: Path,
) -> None:
    folders = folders_in(tmp_path)
    script = b"# strength: verifies\necho 'made-up: the total adds up'\n"
    ref = folders.put("made-up-check", script)
    check = folders.check()
    unmeasured = asyncio.run(check.run(ref, result_of()))
    path = measured_path(folders.checks, ref.name)
    path.write_text(json.dumps({**CLEAN, "check_hash": ref.hash}))
    clean = asyncio.run(check.run(ref, result_of()))
    path.write_text(json.dumps({**CLEAN, "check_hash": ref.hash, "caught": 3}))
    missed = asyncio.run(check.run(ref, result_of()))
    assert (unmeasured.strength, unmeasured.measured) == ("necessary_only", "none")
    assert (clean.strength, clean.measured) == ("verifies", "clean")
    assert (missed.strength, missed.measured) == ("necessary_only", "missed")


def test_a_check_that_did_not_run_its_bytes_is_not_measured(tmp_path: Path) -> None:
    folders = folders_in(tmp_path)
    script = b"# strength: verifies\necho 'made-up: the total adds up'\n"
    claimed = ref_of("made-up-check", script)
    folders.put("made-up-check", b"# strength: verifies\necho changed\n")
    path = measured_path(folders.checks, claimed.name)
    path.write_text(json.dumps({**CLEAN, "check_hash": claimed.hash}))
    verdict = asyncio.run(folders.check().run(claimed, result_of()))
    assert (verdict.outcome, verdict.strength, verdict.measured) == (
        "unknown",
        "necessary_only",
        "none",
    )


def test_a_check_the_executor_could_not_start_is_not_measured(tmp_path: Path) -> None:
    folders = folders_in(tmp_path)
    script = b"# strength: verifies\necho 'made-up: the total adds up'\n"
    ref = folders.put("made-up-check", script)
    path = measured_path(folders.checks, ref.name)
    path.write_text(json.dumps({**CLEAN, "check_hash": ref.hash}))
    down = Failure(
        kind="unavailable",
        effect="none",
        message="The wall needs macOS, and this is linux.",
        source="Executor/fake",
    )
    verdict = asyncio.run(folders.check(lambda command: down).run(ref, result_of()))
    assert (verdict.outcome, verdict.strength, verdict.measured) == (
        "unknown",
        "necessary_only",
        "none",
    )
