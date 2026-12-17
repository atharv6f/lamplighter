"""What a measurement of coding work left: processes, and files beside the copies."""

import subprocess
import sys
import uuid
from pathlib import Path

import pytest

from scripts.measure.coding_leftovers import (
    end_left,
    left_files,
    left_processes,
    named_in,
    run_scratches,
    working_in,
)

ROOT = Path("/made/up/lamplighter-kills-1")


def test_a_process_line_naming_the_folder_is_found() -> None:
    listing = (
        f"  101 /usr/bin/python3 -c sleep {ROOT}\n"
        "  102 /bin/sleep 300\n"
        f"  104 /bin/ls {ROOT}-other {ROOT}0\n"
        f"  103 /bin/sh -c ls {ROOT}/copies\n"
    )
    assert named_in(listing, ROOT) == {
        101: f"/usr/bin/python3 -c sleep {ROOT}",
        103: f"/bin/sh -c ls {ROOT}/copies",
    }


def test_a_process_working_in_the_folder_is_found_and_a_neighbour_is_not() -> None:
    listing = (
        f"p201\nfcwd\nn{ROOT}/copies/checks/a/tree\n"
        "p202\nfcwd\nn/made/up/elsewhere\n"
        f"p203\nfcwd\nn{ROOT}-other\n"
        f"p204\nfcwd\nn{ROOT}\n"
    )
    assert working_in(listing, ROOT) == {
        201: f"works in {ROOT}/copies/checks/a/tree",
        204: f"works in {ROOT}",
    }


@pytest.mark.mac
def test_a_process_naming_the_folder_or_working_in_it_is_left(tmp_path: Path) -> None:
    root = tmp_path / f"made-up-{uuid.uuid4().hex}"
    root.mkdir()
    assert left_processes(root) == {}
    sleep = [sys.executable, "-c", "import time; time.sleep(30)"]
    named = subprocess.Popen([*sleep, str(root)])
    working = subprocess.Popen(sleep, cwd=root)
    try:
        assert set(left_processes(root)) == {named.pid, working.pid}
    finally:
        for sleeper in (named, working):
            sleeper.kill()
            sleeper.wait()


def test_each_process_left_is_killed() -> None:
    sleep = [sys.executable, "-c", "import time; time.sleep(30)"]
    left = subprocess.Popen(sleep)
    try:
        # A process gone already is no failure.
        end_left({left.pid: "made-up", 2**22 + 7: "gone"})
        assert left.wait(timeout=10) == -9
    finally:
        left.kill()
        left.wait()


def made(code_dir: Path, *paths: str) -> None:
    """Make each path under `code_dir`, a folder when it ends in a slash."""
    for path in paths:
        place = code_dir / path
        if path.endswith("/"):
            place.mkdir(parents=True)
        else:
            place.parent.mkdir(parents=True, exist_ok=True)
            place.touch()


def test_a_copy_keeps_its_files_and_nothing_else_may_stay(tmp_path: Path) -> None:
    made(
        tmp_path,
        "copies/w1/",
        "records/w1.json",
        "walls/w1",
        "walls/w1.twin",
        "walls/w1.0123456789abcdef.sb",
        "checks/fill-shop/",
        "removing/",
    )
    assert left_files(tmp_path) == []
    made(tmp_path, "checks/t1/tree/", "walls/t1", "removing/copy-w2/")
    assert left_files(tmp_path) == ["checks/t1", "removing/copy-w2", "walls/t1"]


def test_no_folders_leave_nothing(tmp_path: Path) -> None:
    assert left_files(tmp_path) == []


def test_each_tests_run_left_beside_the_copies_names_its_scratch(
    tmp_path: Path,
) -> None:
    assert run_scratches(tmp_path) == []
    for name in ("b2", "a1"):
        (tmp_path / "checks" / name).mkdir(parents=True)
    assert run_scratches(tmp_path) == [
        Path("/Users/Shared/lamplighter-tests-a1"),
        Path("/Users/Shared/lamplighter-tests-b2"),
    ]
