"""The image program's wall: its profile's text and the words that start it."""

import os
import sys
from pathlib import Path

from lamplighter.adapters.seatbelt import image_wall
from lamplighter.adapters.seatbelt.profile import (
    PROFILES,
    TERMINALS_SHUT,
    image_program_text,
)

IMAGE_PROGRAM = image_program_text(0)


def test_the_image_program_reads_python_and_itself_and_writes_nothing() -> None:
    lines = IMAGE_PROGRAM.splitlines()
    assert lines[:2] == ["(version 1)", "(deny default)"]
    # The last rule that matches decides, so the opening comes after the
    # closing of `/Users`, and the store is closed after both.
    home_closed = lines.index('  (subpath "/Users")')
    assert home_closed < lines.index('  (subpath (param "PACKAGES"))')
    assert TERMINALS_SHUT in lines
    assert lines[-1] == '(deny file-read* file-write* (subpath (param "STATE")))'
    assert [line for line in lines if line.startswith("(allow file-write")] == [
        "(allow file-write-data"
    ]
    assert '(path "/dev/null")' in lines[lines.index("(allow file-write-data") + 1]


def test_the_image_program_connects_to_nothing_and_starts_nothing_else() -> None:
    assert "network" not in IMAGE_PROGRAM
    lines = IMAGE_PROGRAM.splitlines()
    starts = [line for line in lines if "process-exec" in line or "-fork" in line]
    # The last rule that matches decides.
    assert starts == [
        "(allow process-exec)",
        "(allow process-fork)",
        "(deny process-fork)",
        "(deny process-exec)",
        '(allow process-exec (subpath (param "PYTHON")))',
    ]


def test_the_image_program_s_profile_is_not_one_of_the_wall_s() -> None:
    # The wall's hash, and the config id it is part of, stay as they were.
    assert IMAGE_PROGRAM not in PROFILES.values()


def test_the_words_name_each_place_by_its_real_path(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    linked = tmp_path / "linked"
    linked.symlink_to(real)
    words = image_wall(str(linked / "child.py"), str(linked / "store"), [str(linked)])
    resolved = os.path.realpath(real)
    assert words == (
        "/usr/bin/sandbox-exec",
        "-p",
        image_program_text(1),
        f"-DPACKAGES={os.path.realpath(sys.prefix)}",
        f"-DPYTHON={os.path.realpath(sys.base_prefix)}",
        f"-DPROGRAM={resolved}/child.py",
        f"-DSTATE={resolved}/store",
        f"-DPROTECTED_0={resolved}",
        "--",
    )


def test_a_protected_checkout_is_closed_before_the_program_in_it_opens() -> None:
    lines = image_program_text(2).splitlines()
    # The last rule that matches decides. The other way round, the checkout's
    # own Python could not start, so no image could be opened.
    closed = lines.index('  (subpath (param "PROTECTED_1")))')
    assert lines.index("(allow file-read*)") < closed
    for opened in (
        "(allow file-read-metadata (vnode-type DIRECTORY))",
        '  (subpath (param "PACKAGES"))',
        '  (literal (param "PROGRAM")))',
    ):
        assert lines.index(opened, closed) > closed
    assert lines[-1] == '(deny file-read* file-write* (subpath (param "STATE")))'
