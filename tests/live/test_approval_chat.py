"""A live chat that asks for your yes twice: once you say yes, once no. It costs money.

The default test run leaves it out. Run it by hand on a Mac, with the key
in the Keychain:

    uv run pytest -m live -s tests/live/test_approval_chat.py

It starts the real `lamplighter chat` in a pseudo-terminal, on settings of
its own: a store, work folder and scratch folder in the test's folder, and
a money limit of $0.25 a run, so the two runs cost at most $0.50. No rule
of those settings allows `shell`, so each call asks. The prompts are made up.
"""

import json
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

from lamplighter.ports import APPROVAL_ANSWERED, RUN_END, JsonValue
from tests.pty_terminal import CTRL_D, Terminal

pytestmark = pytest.mark.live

ROOT = Path(__file__).parents[2]
LAMPLIGHTER = str(Path(sys.executable).parent / "lamplighter")
# A model call and a command take seconds. This is far above both.
SECONDS = 180.0
ASKS = "shell asks for your yes"


def settings_in(folder: Path) -> Path:
    """Write settings whose folders are all in `folder`, and give their path."""
    text = (ROOT / "lamplighter.toml").read_text()
    for old, new in (
        ('dir = "~/.lamplighter"', f'dir = "{folder / "store"}"'),
        ('work_dir = "~/lamplighter-work"', f'work_dir = "{folder / "work"}"'),
        (
            'scratch_dir = "~/Library/Caches/Lamplighter"',
            f'scratch_dir = "{folder / "scratch"}"',
        ),
        ('own_dir = "~/.config/lamplighter"', f'own_dir = "{folder / "own"}"'),
        ("max_micro_dollars = 1_000_000", "max_micro_dollars = 250_000"),
    ):
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    # The settings folder is protected, so it holds none of the others.
    path = folder / "settings" / "lamplighter.toml"
    path.parent.mkdir()
    path.write_text(text)
    return path


def payloads(store: Path, kind: str) -> list[dict[str, JsonValue]]:
    """Give the payload of each saved event of `kind`, read from the file read only."""
    connection = sqlite3.connect(f"{(store / 'state.db').as_uri()}?mode=ro", uri=True)
    try:
        rows = connection.execute(
            "SELECT payload FROM events WHERE type = ? ORDER BY pos", (kind,)
        ).fetchall()
    finally:
        connection.close()
    return [json.loads(row[0]) for row in rows]


def asked_and_answered(
    terminal: Terminal, store: Path, line: str, answer: bytes, runs: int
) -> None:
    """Type `line`, answer the question it brings, and wait for its run to end.

    The end is read from the store, since the screen shows no mark of it
    that a reply could not also hold.
    """
    at = len(terminal.seen)
    terminal.type(line.encode() + b"\n")
    asked = terminal.find(ASKS, at, SECONDS)
    assert asked is not None, terminal.seen
    terminal.type(answer + b"\n")
    deadline = time.monotonic() + SECONDS
    while len(payloads(store, RUN_END)) < runs:
        assert time.monotonic() < deadline, terminal.seen
        # Read the screen meanwhile, so the chat never waits on a full pty.
        terminal.find("\0", len(terminal.seen), 1.0)


def test_a_yes_runs_the_command_and_a_no_does_not(tmp_path: Path) -> None:
    settings = settings_in(tmp_path)
    store = tmp_path / "store"
    terminal = Terminal.running([LAMPLIGHTER, "--config", str(settings), "chat"])
    try:
        assert terminal.find("> ", 0, SECONDS) is not None, terminal.seen
        asked_and_answered(
            terminal,
            store,
            "Use the shell tool to run exactly this command: echo hello > hello.txt",
            b"yes",
            1,
        )
        asked_and_answered(
            terminal,
            store,
            "Use the shell tool to run exactly this command: rm hello.txt",
            b"no",
            2,
        )
        terminal.type(CTRL_D)
        assert terminal.exit_code() == 0
    finally:
        terminal.close()
    print(terminal.seen)
    assert (tmp_path / "work" / "hello.txt").read_text() == "hello\n"
    said = [payload["answer"] for payload in payloads(store, APPROVAL_ANSWERED)]
    assert said == ["yes", "no"]
    report = subprocess.run(
        [LAMPLIGHTER, "--config", str(settings), "report"],
        capture_output=True,
        text=True,
        check=True,
    )
    print(report.stdout)
    assert "Questions asked: 2 (yes 1, no 1, no answer 0, set aside 0" in report.stdout
