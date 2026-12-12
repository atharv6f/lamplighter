"""Diagnostic, not a measurement: run some of lamplighter's test files once in
the tests wall and print, for each failing test, its first error line.

Run from the checkout: PYTHONPATH=. uv run python diag_wall_files.py tests/a.py tests/b.py
Calls no model. Its folder lies in a new folder of the home folder, removed after.
"""

import asyncio
import dataclasses
import sys

from lamplighter.adapters import SystemClock
from lamplighter.app.code_settings import rules_of_repo
from lamplighter.app.main import code_workspace, tests_runner
from lamplighter.ports import Failure, TestJob, WorkspaceRequest, utc_text
from scripts.measure.coding_settings import REPO, coding_settings

FILES = tuple(sys.argv[1:])

# Inside the wall: the whole suite with one line per failure (file:line: error),
# written to the run's own temp folder, then grouped so it fits the kept tail.
SUMMARY = r'''
import collections, re, sys
text = open(sys.argv[1], errors="replace").read()
lines = text.splitlines()
print("COUNTS:", [l for l in lines if " passed" in l or " failed" in l or " error" in l][-1:])
ids = collections.Counter()
for l in lines:
    if l.startswith(("FAILED tests/", "ERROR tests/")):
        kind, rest = l.split(" ", 1)
        ids[kind + " " + rest.split("::")[0]] += 1
print("BY FILE:")
for k, n in sorted(ids.items(), key=lambda x: -x[1]):
    print(f"  {n:4d} {k}")
# Each failure's section starts with a line of underscores naming the test;
# its first "E " line, and the file:line above it, say why.
why = collections.Counter()
example = {}
section = None
where = ""
seen = False
for l in lines:
    m = re.match(r"^_{3,} (.+?) _{3,}$", l)
    if m:
        section, where, seen = m.group(1), "", False
        continue
    if section is None or seen:
        continue
    w = re.match(r"^(\S+\.py):(\d+): ", l)
    if w:
        where = re.sub(r"^.*?/(tests|src|lib/python3\.\d+)/", r"\1/", w.group(1)) + ":" + w.group(2)
    if l.startswith("E "):
        msg = l[1:].strip()
        msg = re.sub(r"/(private/)?tmp/[\w.-]+", "/tmp/X", msg)
        msg = re.sub(r"/Users/\S+?/checks/\w+", "<run>", msg)
        msg = re.sub(r"0x[0-9a-f]+|\b\d{3,}\b", "N", msg)[:200]
        key = f"{where}: {msg}"
        why[key] += 1
        example.setdefault(key, section)
        seen = True
print("WHY (where, first E line; one test that shows it):")
for k, n in why.most_common(150):
    print(f"  {n:4d} {k}  [{example[k][:90]}]")
'''

SCRIPT = (
    'uv run --frozen pytest -q -n auto --dist worksteal -p no:cacheprovider'
    ' -rfE --tb=short "$@" > "$TMPDIR/out.txt" 2>&1;'
    ' uv run --frozen python -c "$SUMMARY_CODE" "$TMPDIR/out.txt"'
)


async def run() -> str:
    with coding_settings("tests-wall-diag", None) as (_own, config):
        code = config.code
        assert code is not None
        (repo,) = code.repos
        clock = SystemClock()
        workspace = code_workspace(config, code, clock)
        runner = tests_runner(config, code, clock, workspace)
        request = WorkspaceRequest(REPO, None, None, "code", None, False, False, None)
        handle = await workspace.create("diag-wall", request, utc_text(clock.now()))
        if isinstance(handle, Failure):
            return f"copy not made: {handle.message}"
        try:
            saved = await workspace.diff("diag-wall", utc_text(clock.now()))
            if isinstance(saved, Failure) or saved.commit is None:
                return f"copy not saved: {saved}"
            rules = rules_of_repo(repo, code)
            command = ("/usr/bin/env", f"SUMMARY_CODE={SUMMARY}", "/bin/sh", "-c", SCRIPT, "sh", *FILES)
            asked = dataclasses.replace(rules, command=command, record=())
            report = await runner.run(TestJob("diag-wall", saved.commit, asked, ()))
            return (
                f"ended {report.ended}, exit {report.exit_code}, {report.ms / 1000:.0f} s\n"
                + report.output_tail
            )
        finally:
            await workspace.end_processes("diag-wall")
            await workspace.discard("diag-wall")


if __name__ == "__main__":
    print(asyncio.run(run()))
    sys.exit(0)
