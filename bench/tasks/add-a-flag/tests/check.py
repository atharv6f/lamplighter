"""wordcount.py prints the words, and with --lines the lines too, on the check's files."""

import sys
from pathlib import Path

APP = Path("/app")
TESTS = Path("/tests")


def fail(rule: str, found: str = "") -> None:
    # A broken rule prints its line from rules.txt word for word, and what
    # was found goes on a line of its own, so the rule line can be shown
    # on its own.
    print(rule, file=sys.stderr)
    if found:
        print(found, file=sys.stderr)
    sys.exit(1)


def text(path: str, rule: str) -> str:
    found = APP / path
    if found.is_symlink() or not found.is_file():
        fail(rule, f"{path} is not a regular file")
    return found.read_text(encoding="utf-8")


import subprocess

EXPECTED = {'poem.txt': (11, 4), 'no_newline.txt': (8, 1), 'empty.txt': (0, 0)}
RUNS = "Rule: wordcount.py runs without an error, with or without --lines."
UNCHANGED = "Rule: Without the flag, wordcount.py prints what it printed before."
LINES = "Rule: With --lines, before or after the file, wordcount.py prints the words line and then a lines line."


def run(*args: str) -> str:
    done = subprocess.run(
        ["python3", str(APP / "wordcount.py"), *args],
        capture_output=True, text=True, timeout=30,
    )
    if done.returncode != 0:
        fail(RUNS, f"wordcount.py {' '.join(args)} ended with {done.returncode}.")
    return done.stdout


for name, (words, lines) in EXPECTED.items():
    path = str(TESTS / name)
    if run(path) != f"words: {words}\n":
        fail(UNCHANGED, f"The output for {name} changed.")
    both = f"words: {words}\nlines: {lines}\n"
    if run("--lines", path) != both or run(path, "--lines") != both:
        fail(LINES, f"The output for {name} is not {both!r}.")
