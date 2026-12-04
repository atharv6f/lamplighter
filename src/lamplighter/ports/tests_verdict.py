"""The tests check's verdict on one snapshot: first the change's rules, then the tests.

Pure. In `ports`, since the check in the core and the `run_tests` tool, an
adapter, both give it. A pass is only necessary: code the tests import
runs in the test process and can change what it reports.
"""

import hashlib
import re
from collections.abc import Iterable, Sequence

from lamplighter.ports.json_text import canonical_json
from lamplighter.ports.plain import to_plain
from lamplighter.ports.test_rules import TestRules
from lamplighter.ports.test_runner import LinesSeen, TestEnd, TestJob, TestReport
from lamplighter.ports.tool_provider import TestsOnTree
from lamplighter.ports.verdict import (
    MOST_EVIDENCE,
    MOST_EVIDENCE_CHARS,
    TESTS_PREFIX,
    CheckOutcome,
    CheckVerdict,
    Evidence,
)
from lamplighter.ports.visible_text import visible_text
from lamplighter.ports.workspace import ChangedFile, Snapshot
from lamplighter.ports.workspace_rules import (
    TreeEntry,
    is_python_path,
    is_runner_name,
    is_under,
    name_key,
    protected_paths,
)

# Files Python or the system loads as code that no one can read in a diff.
_LOADABLE = (".pyc", ".pyo", ".pyd", ".so", ".dylib", ".pth", ".zip", ".egg", ".whl")
# pytest's summary: its counts, or that none ran, then the time it took.
_SUMMARY = re.compile(r"\b(?:\d+ [a-z]+|no tests ran)\b.* in \d+(?:\.\d+)?s\b")
_COLOUR = re.compile(r"\x1b\[[0-9;]*m")
_FAILED = re.compile(r"\b[1-9]\d* (?:failed|errors?)\b")
_HUNK = re.compile(r"@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
# How git writes a byte inside a quoted path, besides three octal digits.
_ESCAPES = {"a": 7, "b": 8, "t": 9, "n": 10, "v": 11, "f": 12, "r": 13}
# The most files with lines no test ran that a footer names, the most
# characters of each and of its path, and the mark of a cut, so what is
# saved for it stays small.
_MOST_MISSED_NAMED = 3
_MOST_MISSED_CHARS = 200
_MOST_PATH_CHARS = 120
_CUT = " …"
# Why tests that did not exit on their own give no answer.
_ENDED: dict[TestEnd, str] = {
    "timed_out": "The tests timed out after {seconds} seconds.",
    "signal": "The tests were ended by a signal.",
    "could_not_run": "The tests could not run.",
    "stopped": "The tests were stopped.",
}


def is_loadable(path: str) -> bool:
    """Say whether Python or the system may load the file at `path` as code
    that no one can read in a diff."""
    return name_key(path).endswith(_LOADABLE)


def check_id_of_tests(repo: str) -> str:
    """Give the check id of a repository's tests."""
    return f"{TESTS_PREFIX}{repo}"


def rules_hash(rules: TestRules) -> str:
    """Give the SHA-256 of the rules' canonical JSON: the check's hash."""
    return hashlib.sha256(canonical_json(to_plain(rules)).encode()).hexdigest()


def test_job_of(workspace_id: str, snapshot: Snapshot, rules: TestRules) -> TestJob:
    """Give the run of the tests on a save, with the Python files it changed.

    Raises ValueError for a save with no commit: only a save with a
    problem has none, and the rules fail it before any test runs.
    """
    if snapshot.commit is None:
        raise ValueError("a snapshot without a problem has no commit")
    changed = tuple(
        file.path
        for file in snapshot.files
        if file.status != "deleted" and is_python_path(file.path)
    )
    return TestJob(workspace_id, snapshot.commit, rules, changed)


def verdict_before_tests(
    snapshot: Snapshot, rules: TestRules, base_entries: Sequence[TreeEntry]
) -> CheckVerdict | None:
    """Give the fail of a save that was refused, a broken rule or a size over a cap.

    None when none holds, so the tests are worth running. `base_entries`
    are the base tree's entries, so a folder you have can be told from a
    path the agent made.
    """
    if snapshot.problem is not None:
        return _verdict("fail", (_note(snapshot.problem),), rules)
    broken = change_problems(snapshot, rules, base_entries)
    if broken:
        return _verdict("fail", _broken_rules(broken), rules)
    over = _over_cap(snapshot, rules)
    if over is not None:
        return _verdict("fail", (_note(over),), rules)
    return None


def verdict_on_tests(
    snapshot: Snapshot,
    report: TestReport | None,
    rules: TestRules,
    base_entries: Sequence[TreeEntry],
) -> CheckVerdict:
    """Give the verdict on a snapshot and its tests' report, None when none ran.

    The first that holds: a fail before the tests; unknown when they did
    not run or did not end on their own; pass when they exited 0 and
    pytest's summary, when there is one, counts no failure; fail.
    """
    before = verdict_before_tests(snapshot, rules, base_entries)
    if before is not None:
        return before
    if report is None:
        return _verdict("unknown", (_note("The tests did not run."),), rules)
    if report.ended != "exited":
        ended = _ENDED[report.ended].format(seconds=rules.seconds)
        return _verdict("unknown", (*_output(report), _note(ended)), rules)
    found = (*_output(report), *_findings(snapshot, report, rules))
    counted = summary_counts_failures(report.output_tail)
    if report.exit_code == 0 and not counted:
        return _verdict("pass", found, rules)
    if report.exit_code == 0:
        said = "The command exited 0, but its summary counts failed tests."
        return _verdict("fail", (*found, _note(said)), rules)
    return _verdict("fail", found, rules)


def change_problems(
    snapshot: Snapshot, rules: TestRules, base_entries: Sequence[TreeEntry]
) -> tuple[str, ...]:
    """Give the reason of each rule of the change a file breaks, rule by rule.

    A runner file deleted counts as changed: it changes what runs. In
    review mode the rules protect nothing and name no runner file, so
    only the last two rules have paths to match.
    """
    folders = _base_folders(base_entries)
    protected = protected_paths(rules)
    files = snapshot.files
    return (
        *(
            f"{_shown(f.path)} is protected and was changed."
            for f in files
            if _changes_protected(f, protected, folders)
        ),
        *(
            f"{_shown(f.path)} is a file the test runner loads, and was changed."
            for f in files
            if is_runner_name(f.path.split("/")[-1], rules.runner_files)
        ),
        *(
            f"{_shown(f.path)} is code Python can load that no one can read in a diff."
            for f in files
            if f.status == "added" and is_loadable(f.path)
        ),
        *(
            f"{_shown(path)} is not plain UTF-8 Python, so the diff may not show"
            " what runs."
            for path in snapshot.not_plain_python
        ),
    )


def lines_not_run(snapshot: Snapshot, seen: Sequence[LinesSeen] | None) -> str | None:
    """Say which changed function lines no test ran, or None when none was seen.

    A changed line is one the diff adds; a line past a cut diff is not
    known, so it is never listed.
    """
    missed = _missed(snapshot, seen)
    if missed is None:
        return None
    if not missed:
        return "Every changed function line ran."
    named = "; ".join(f"{path} {', '.join(spans)}" for path, spans in missed)
    return f"Changed lines no test ran: {named}."


def footer_result(
    snapshot: Snapshot, verdict: CheckVerdict, report: TestReport | None
) -> TestsOnTree | None:
    """Give what the verdict says of the snapshot's tree, for a reply's footer.

    `report` is None when a broken rule kept the tests from starting. None
    when the save was refused, as it then has no tree. The lines no test
    ran are named only for tests that ran to their end, as the verdict
    names them only then.
    """
    if snapshot.tree is None:
        return None
    missed = None
    if report is not None and report.ended == "exited":
        missed = _missed(snapshot, report.seen)
    named = None
    if missed is not None:
        kept = missed[:_MOST_MISSED_NAMED]
        named = tuple(_short(path, spans) for path, spans in kept)
    return TestsOnTree(
        tree=snapshot.tree,
        rules_hash=verdict.check_hash,
        outcome=verdict.outcome,
        started=report is not None,
        missed=named,
        missed_files=0 if missed is None else len(missed),
    )


def summary_counts_failures(tail: str) -> bool:
    """Say whether the tail's last pytest summary line counts a failure or error.

    Colour codes are taken out first: pytest puts one before each count
    when its colour is on.
    """
    plain = _COLOUR.sub("", tail)
    summaries = [line for line in plain.split("\n") if _SUMMARY.search(line)]
    return bool(summaries) and _FAILED.search(summaries[-1]) is not None


def _verdict(
    outcome: CheckOutcome, evidence: tuple[Evidence, ...], rules: TestRules
) -> CheckVerdict:
    return CheckVerdict(
        outcome=outcome,
        strength="necessary_only",
        measured="none",
        evidence=evidence,
        check_id=check_id_of_tests(rules.repo),
        check_hash=rules_hash(rules),
        tainted=False,
    )


def _note(text: str) -> Evidence:
    # A list of paths can be longer than one item of evidence holds.
    if len(text) > MOST_EVIDENCE_CHARS:
        text = text[: MOST_EVIDENCE_CHARS - 2] + " …"
    return Evidence("note", text)


def _broken_rules(broken: Sequence[str]) -> tuple[Evidence, ...]:
    # One item for each, as many as a verdict holds, and the count of the
    # rest in the last.
    if len(broken) <= MOST_EVIDENCE:
        return tuple(Evidence("value", why[:MOST_EVIDENCE_CHARS]) for why in broken)
    kept = broken[: MOST_EVIDENCE - 1]
    rest = f"{len(broken) - len(kept)} more breaks of the change's rules."
    return (
        *(Evidence("value", why[:MOST_EVIDENCE_CHARS]) for why in kept),
        _note(rest),
    )


def _output(report: TestReport) -> tuple[Evidence, ...]:
    # Shown with its hidden characters, which can make it longer, so the
    # cap keeps its end, where pytest writes what matters.
    shown = visible_text(report.output_tail)[-MOST_EVIDENCE_CHARS:]
    if not shown:
        return (_note("The tests printed nothing."),)
    return (Evidence("output", shown),)


def _findings(
    snapshot: Snapshot, report: TestReport, rules: TestRules
) -> tuple[Evidence, ...]:
    # The notes beside the output of tests that ran to their end.
    size = f"The change is {_size(snapshot)}."
    notes = [size, lines_not_run(snapshot, report.seen)]
    new = _new_test_files(snapshot, rules)
    if new:
        notes.append(f"New test files no check ran: {', '.join(new)}.")
    return tuple(_note(note) for note in notes if note is not None)


def _size(snapshot: Snapshot) -> str:
    lines = _count(snapshot.added + snapshot.removed, "line")
    return f"{lines} in {_count(len(snapshot.files), 'file')}"


def _over_cap(snapshot: Snapshot, rules: TestRules) -> str | None:
    lines, files = snapshot.added + snapshot.removed, len(snapshot.files)
    too_long = rules.max_lines is not None and lines > rules.max_lines
    too_wide = rules.max_files is not None and files > rules.max_files
    if not (too_long or too_wide):
        return None
    caps = [
        _count(cap, word)
        for cap, word in ((rules.max_lines, "line"), (rules.max_files, "file"))
        if cap is not None
    ]
    return (
        f"The change is {_size(snapshot)}, over the cap of {' and '.join(caps)}."
        " Split the work."
    )


def _count(number: int, word: str) -> str:
    return f"{number} {word}" if number == 1 else f"{number} {word}s"


def _base_folders(entries: Iterable[TreeEntry]) -> frozenset[str]:
    # Each folder the base has, by its key: every folder entry, and every
    # folder an entry lies in, for a list that names files alone.
    folders: set[str] = set()
    for entry in entries:
        parts = name_key(entry.path).split("/")
        if entry.kind == "tree":
            folders.add("/".join(parts))
        folders.update("/".join(parts[:end]) for end in range(1, len(parts)))
    return frozenset(folders)


def _changes_protected(
    changed: ChangedFile, protected: Sequence[str], folders: frozenset[str]
) -> bool:
    # A file of the base under a protected path may not change at all.
    # A new file may be made only inside a protected folder the base has.
    guards = [p for p in protected if is_under(changed.path, p)]
    if changed.status != "added":
        return bool(guards)
    return any(name_key(p.rstrip("/")) not in folders for p in guards)


def _new_test_files(snapshot: Snapshot, rules: TestRules) -> list[str]:
    # The export takes a protected folder from the base, so a file the
    # change added there never ran. Any other change there broke a rule,
    # and so never reaches the tests.
    protected = protected_paths(rules)
    return [
        _shown(f.path)
        for f in snapshot.files
        if any(is_under(f.path, p) for p in protected)
    ]


def _changed_lines(diff_text: str) -> dict[str, set[int]]:
    # The lines each file's diff adds, by their number in the new file.
    # The counts of each hunk say where it ends, since an added line can
    # itself start with `+++ ` or `@@ `.
    added: dict[str, set[int]] = {}
    path: str | None = None
    old = new = line = 0
    for text in diff_text.split("\n"):
        if old > 0 or new > 0:
            if text.startswith("+"):
                if path is not None:
                    added.setdefault(path, set()).add(line)
                line, new = line + 1, new - 1
            elif text.startswith("-"):
                old -= 1
            elif text.startswith(" "):
                line, old, new = line + 1, old - 1, new - 1
        elif text.startswith("+++ "):
            path = _diff_path(text[4:])
        elif (hunk := _HUNK.match(text)) is not None:
            old = 1 if hunk.group(1) is None else int(hunk.group(1))
            line = int(hunk.group(2))
            new = 1 if hunk.group(3) is None else int(hunk.group(3))
    return added


def _diff_path(text: str) -> str | None:
    # The new side's path, None for a file the change deleted. Git ends the
    # line with a tab when the path holds a space, and quotes a path with
    # an unusual byte, as C writes a string.
    text = text.removesuffix("\t")
    named = _unquoted(text) if text.startswith('"') else text
    return named[2:] if named.startswith("b/") else None


def _unquoted(text: str) -> str:
    body, raw, at = text[1:-1], bytearray(), 0
    while at < len(body):
        if body[at] != "\\":
            raw += body[at].encode()
            at += 1
        elif body[at + 1] in _ESCAPES:
            raw.append(_ESCAPES[body[at + 1]])
            at += 2
        elif body[at + 1] in '"\\':
            raw += body[at + 1].encode()
            at += 2
        else:
            raw.append(int(body[at + 1 : at + 4], 8))
            at += 4
    return raw.decode("utf-8", "surrogateescape")


def _missed(
    snapshot: Snapshot, seen: Sequence[LinesSeen] | None
) -> list[tuple[str, list[str]]] | None:
    # Each file with changed function lines no test ran, by path: its path
    # as shown and its spans. Empty when every one ran, None when no line
    # was seen.
    if not seen:
        return None
    changed = _changed_lines(snapshot.diff_text)
    missed: list[tuple[str, list[str]]] = []
    for item in sorted(seen, key=lambda item: item.path):
        lines = set(item.lines) & changed.get(item.path, set())
        left = sorted(lines - set(item.ran))
        if left:
            missed.append((_shown(item.path), _spans(left)))
    return missed


def _short(path: str, spans: Sequence[str]) -> str:
    # A file's path and spans in at most `_MOST_MISSED_CHARS`. A cut falls
    # between whole spans and is marked, so no number is cut short into a
    # line that was not missed. A path too long is cut and marked first.
    whole = f"{path} {', '.join(spans)}"
    if len(whole) <= _MOST_MISSED_CHARS:
        return whole
    if len(path) > _MOST_PATH_CHARS:
        path = path[: _MOST_PATH_CHARS - 1] + "…"
    kept = path
    for number, span in enumerate(spans):
        longer = f"{kept} {span}" if number == 0 else f"{kept}, {span}"
        if len(longer) + len(_CUT) > _MOST_MISSED_CHARS:
            return kept + _CUT
        kept = longer
    return kept


def _spans(lines: Sequence[int]) -> list[str]:
    # 41, 42, 43, 44 and 60 are written `41-44` and `60`.
    spans: list[list[int]] = []
    for number in lines:
        if spans and number == spans[-1][1] + 1:
            spans[-1][1] = number
        else:
            spans.append([number, number])
    return [f"{a}" if a == b else f"{a}-{b}" for a, b in spans]


def _shown(path: str) -> str:
    return visible_text(path)
