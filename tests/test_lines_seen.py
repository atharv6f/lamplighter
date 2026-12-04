"""Reading the recorder's records, which the tests could have written."""

import json
import os
from pathlib import Path

from lamplighter.adapters.test_runner.lines_seen import (
    MOST_RECORD_BYTES,
    MOST_RECORDS,
    MOST_TOTAL_BYTES,
    lines_seen,
)
from lamplighter.ports import LinesSeen

WANTED = ("shop/prices.py", "shop/cart.py")


def record(out: Path, name: str, data: object) -> None:
    (out / name).write_text(json.dumps(data))


def seen(lines: list[int], ran: list[int]) -> dict[str, list[int]]:
    return {"lines": lines, "ran": ran}


def test_records_of_several_processes_are_merged(tmp_path: Path) -> None:
    record(tmp_path, "lines-10-0.json", {"shop/prices.py": seen([2, 3], [2])})
    record(tmp_path, "lines-11-0.json", {"shop/prices.py": seen([2, 3], [3])})
    record(tmp_path, "lines-11-1.json", {"shop/cart.py": seen([5], [])})
    assert lines_seen(str(tmp_path), WANTED) == (
        LinesSeen("shop/cart.py", (5,), ()),
        LinesSeen("shop/prices.py", (2, 3), (2, 3)),
    )


def test_only_the_wanted_paths_are_taken(tmp_path: Path) -> None:
    record(tmp_path, "lines-1-0.json", {"shop/other.py": seen([1], [1])})
    assert lines_seen(str(tmp_path), WANTED) == ()


def test_a_file_not_named_as_the_recorder_names_is_passed_over(
    tmp_path: Path,
) -> None:
    for name in ("lines.json", "lines-1-0.json.part", "other-1-0.json"):
        record(tmp_path, name, {"shop/prices.py": seen([1], [1])})
    assert lines_seen(str(tmp_path), WANTED) == ()


def test_a_record_of_the_wrong_shape_is_passed_over(tmp_path: Path) -> None:
    shapes: list[object] = [
        [],
        {"shop/prices.py": []},
        {"shop/prices.py": {"lines": [1]}},
        {"shop/prices.py": seen([1], [True])},
        {"shop/prices.py": seen([0], [])},
        {"shop/prices.py": {"lines": ["1"], "ran": []}},
    ]
    for number, shape in enumerate(shapes):
        record(tmp_path, f"lines-1-{number}.json", shape)
    (tmp_path / "lines-2-0.json").write_text('{"shop/prices.py": ')
    (tmp_path / "lines-3-0.json").write_text("[" * 100_000)
    assert lines_seen(str(tmp_path), WANTED) == ()


def test_a_link_in_place_of_a_record_is_not_followed(tmp_path: Path) -> None:
    yours = tmp_path / "yours.json"
    record(tmp_path, "yours.json", {"shop/prices.py": seen([1], [1])})
    out = tmp_path / "out"
    out.mkdir()
    (out / "lines-1-0.json").symlink_to(yours)
    assert lines_seen(str(out), WANTED) == ()


def test_a_link_in_place_of_the_folder_is_not_followed(tmp_path: Path) -> None:
    yours = tmp_path / "yours"
    yours.mkdir()
    record(yours, "lines-1-0.json", {"shop/prices.py": seen([1], [1])})
    (tmp_path / "out").symlink_to(yours)
    assert lines_seen(str(tmp_path / "out"), WANTED) == ()


def test_a_missing_folder_holds_no_record(tmp_path: Path) -> None:
    assert lines_seen(str(tmp_path / "gone"), WANTED) == ()


def test_a_record_over_its_cap_is_passed_over(tmp_path: Path) -> None:
    record(tmp_path, "lines-1-0.json", {"shop/prices.py": seen([1], [1])})
    with open(tmp_path / "lines-1-0.json", "r+b") as grown:
        grown.truncate(MOST_RECORD_BYTES + 1)
    assert lines_seen(str(tmp_path), WANTED) == ()


def test_at_most_a_thousand_records_are_read(tmp_path: Path) -> None:
    for number in range(MOST_RECORDS):
        (tmp_path / f"lines-1-{number:05d}.json").write_text("{}")
    # Its name sorts after every other, so it is the one left out.
    record(tmp_path, "lines-2-0.json", {"shop/prices.py": seen([1], [1])})
    assert lines_seen(str(tmp_path), WANTED) == ()
    os.remove(tmp_path / "lines-1-00000.json")
    assert lines_seen(str(tmp_path), WANTED) == (
        LinesSeen("shop/prices.py", (1,), (1,)),
    )


def test_records_past_the_total_cap_are_passed_over(tmp_path: Path) -> None:
    # Four records just under the cap of each fill the total cap, but for
    # a few bytes, so a fifth of any size is left out.
    for number in range(MOST_TOTAL_BYTES // MOST_RECORD_BYTES):
        with open(tmp_path / f"lines-1-{number}.json", "wb") as big:
            big.write(b"{}" + b" " * (MOST_RECORD_BYTES - 10))
    record(tmp_path, "lines-2-0.json", {"shop/prices.py": seen([1], [1])})
    assert lines_seen(str(tmp_path), WANTED) == ()
    os.remove(tmp_path / "lines-1-0.json")
    assert lines_seen(str(tmp_path), WANTED) == (
        LinesSeen("shop/prices.py", (1,), (1,)),
    )
