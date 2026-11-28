"""The reading of a shell line against bash itself, on random lines.

Each line `shell_words` reads must give the words bash passes to the
command. The default run uses this machine's bash, which is 5.x in the
Linux job. The copy marked `sandbox` runs on the macOS job and on the Mac,
where `/bin/bash` is 3.2. `LAMPLIGHTER_BASH_LINES` sets how many lines each
part tries, 2,000 when it is not set.
"""

import os
import random
import string
import subprocess
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from lamplighter.core.shell_words import RESERVED_WORDS, shell_words

BASH = "/bin/bash"
LINES = int(os.environ.get("LAMPLIGHTER_BASH_LINES", "2000"))
# Lines are read by one bash per batch, so a run takes seconds.
BATCH = 2_000
PLAIN = string.ascii_letters + string.digits + "-_./:,+@%="
# Every mark bash treats as special somewhere, so the third part sees lines
# that the reading must refuse, beside ones it reads.
SPECIAL = list("$`\\!*?[]{}~#;&|<>()^\t\n") + ["$(", "${", "<<", "&&", "||", "\r"]

COPIES = [
    pytest.param("here", id="this-bash"),
    pytest.param("mac", id="mac-bash", marks=pytest.mark.sandbox),
]


def _word(rng: random.Random) -> str:
    kind = rng.randrange(6)
    body = "".join(rng.choice(PLAIN) for _ in range(rng.randrange(0, 6)))
    if kind == 0:
        return f"'{body}'"
    if kind == 1:
        return f'"{body}"'
    if kind == 2:
        return f"{body}'{rng.choice(PLAIN)} {rng.choice(PLAIN)}'{body}"
    if kind == 3:
        return f'{body}"{rng.choice(PLAIN)}"'
    return body or rng.choice(PLAIN)


def _plain_line(rng: random.Random) -> str:
    words = [_word(rng) for _ in range(rng.randrange(1, 7))]
    gaps = [" " * rng.randrange(1, 3) for _ in words]
    return "".join(f"{gap}{word}" for gap, word in zip(gaps, words, strict=True))


def _mixed_line(rng: random.Random) -> str:
    pieces = [*SPECIAL, *(_word(rng) for _ in range(8)), " ", " ", "'", '"']
    return "".join(rng.choice(pieces) for _ in range(rng.randrange(1, 9)))


def _argv_lines(lines: list[str], folder: Path) -> Iterator[tuple[str, ...]]:
    """Give, for each line, the words bash passes to the command it runs.

    PATH is a folder that holds a program for each first word the reading
    gives, and each prints its own name and its arguments. bash 3.2 has no
    `command_not_found_handle`, so the first word is caught this way. The
    program reads its name from the path bash ran, which is built from the
    word as bash sees it, so a word that differs from the file only in case
    is still its own. A first word bash sees otherwise runs no program and
    gives no words.
    """
    programs = folder / "programs"
    programs.mkdir(exist_ok=True)
    echo = folder / "echo"
    echo.write_text('#!/bin/sh\nprintf \'%s\\0\' "${0##*/}" "$@"\n')
    echo.chmod(0o755)
    for line in lines:
        words = shell_words(line)
        assert words, line
        program = programs / words[0]
        if not program.exists():
            program.symlink_to(echo)
    for start in range(0, len(lines), BATCH):
        chunk = lines[start : start + BATCH]
        script = [f"PATH={programs}"]
        for line in chunk:
            script.append(f"{line}\nprintf '\\2'")
        records = _records("\n".join(script), len(chunk))
        for record in records:
            yield _split(record)


def _records(script: str, count: int) -> list[bytes]:
    # The script goes in on standard input, which has no length limit.
    ran = subprocess.run(
        [BASH, "--norc", "--noprofile", "-s"],
        input=script.encode(),
        capture_output=True,
        timeout=600,
        env={"LC_ALL": "C"},
        check=False,
    )
    records = ran.stdout.split(b"\x02")[:-1]
    assert len(records) == count, ran.stderr[-500:]
    return records


def _split(record: bytes) -> tuple[str, ...]:
    return tuple(part.decode() for part in record.split(b"\0")[:-1])


def _not_builtin(
    rng: random.Random, line_of: Callable[[random.Random], str]
) -> list[str]:
    builtins = subprocess.run(
        [BASH, "-c", "compgen -b"], capture_output=True, text=True, check=True
    ).stdout.split()
    found: list[str] = []
    while len(found) < LINES:
        line = line_of(rng)
        words = shell_words(line)
        # A first word with a slash is run as a path, never looked up, and
        # `..` names a folder, so no program can have that name.
        first = words[0] if words else ""
        if first and first not in builtins and "/" not in first and first != "..":
            found.append(line)
    return found


@pytest.mark.parametrize("copy", COPIES)
def test_the_words_of_a_plain_line_are_the_ones_bash_passes(
    copy: str, tmp_path: Path
) -> None:
    del copy
    rng = random.Random(1)
    lines = _not_builtin(rng, _plain_line)
    for line, argv in zip(lines, _argv_lines(lines, tmp_path), strict=True):
        assert shell_words(line) == argv, line


@pytest.mark.parametrize("copy", COPIES)
def test_the_words_of_printf_are_the_ones_bash_passes(
    copy: str, tmp_path: Path
) -> None:
    # The words after the first, as bash gives them to a builtin.
    del copy
    rng = random.Random(2)
    lines = [_plain_line(rng) for _ in range(LINES)]
    script = "\n".join(f"printf '%s\\0' {line}\nprintf '\\2'" for line in lines)
    records = _records(script, len(lines))
    for line, record in zip(lines, records, strict=True):
        words = shell_words(f"printf {line}")
        assert words is not None, line
        assert words[1:] == _split(record), line


@pytest.mark.parametrize("copy", COPIES)
def test_every_line_with_special_marks_that_is_read_gives_bashs_words(
    copy: str, tmp_path: Path
) -> None:
    del copy
    rng = random.Random(3)
    lines = _not_builtin(rng, _mixed_line)
    for line, argv in zip(lines, _argv_lines(lines, tmp_path), strict=True):
        assert shell_words(line) == argv, line


@pytest.mark.parametrize("copy", COPIES)
def test_every_reserved_word_of_this_bash_is_refused(copy: str) -> None:
    # bash 3.2 has no coproc, so the list may hold more than this bash.
    del copy
    listed = subprocess.run(
        [BASH, "-c", "compgen -k"], capture_output=True, text=True, check=True
    ).stdout.split()
    assert set(listed) - {"!", "[[", "]]", "{", "}"} <= RESERVED_WORDS
