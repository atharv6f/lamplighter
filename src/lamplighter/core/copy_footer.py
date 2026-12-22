"""The footer's line for a coding session's copy, from the run's newest save. Pure."""

from lamplighter.core.reply_footer import one_line
from lamplighter.core.run_view import SavedCopy
from lamplighter.ports import TestRules, TestsOnTree, rules_hash

NO_TESTS = "Tests: not run on this snapshot."
RULE_BROKEN = "the change breaks a rule of the tests check, so no test ran."


def copy_line(
    saved: SavedCopy, tests: TestsOnTree | None, rules: TestRules | None
) -> str:
    """Give the copy's footer line: what the save holds, or why there is none.

    `tests` is the session's newest tests result, and `rules` the test
    rules the run has now. The result is named only when it is on this
    save's tree and under these rules, with the lines no test ran. The
    reason a save failed is the workspace's own text, so it is made one
    line first, as every footer line built from outside text is.
    """
    # A failed save's message is shown even when empty, so it never reads
    # as a good one.
    reason = saved.failed if saved.failed is not None else saved.problem
    if reason is not None:
        why = one_line(reason).rstrip(".")
        said = f"not saved: {why}" if why else "not saved"
        return f"[Workspace {saved.workspace_id}: {said}.]"
    files = "1 file" if saved.file_count == 1 else f"{saved.file_count} files"
    counts = f"{files}, +{saved.added} -{saved.removed}"
    # With no command of the harness's, the agent ran the tests itself and its
    # reply says what came of them.
    if rules is not None and not rules.command:
        return f"[Workspace {saved.workspace_id}: {counts}.]"
    words = _tests_words(saved, tests, rules)
    return f"[Workspace {saved.workspace_id}: {counts}. {words}]"


def lines_no_test_ran(
    saved: SavedCopy, tests: TestsOnTree | None, rules: TestRules | None
) -> str | None:
    """Give the sentence naming the changed lines no test ran on this save.

    None when no tests result is on this save's tree under these rules, as
    `copy_line` reads one, or when it saw no line.
    """
    if tests is None or not tests.started or not _on_this_save(saved, tests, rules):
        return None
    return _missed_words(tests)


def tests_said(tests: TestsOnTree) -> str | None:
    """Give the sentence beside a tests outcome, or None when there is none.

    It names the changed lines no test ran, or says why no test ran at all.
    Tests that did not pass get no sentence on those lines: it would stand
    where the reason belongs, and it is not the reason.
    """
    if not tests.started:
        return f"{RULE_BROKEN[0].upper()}{RULE_BROKEN[1:]}"
    return _missed_words(tests) if tests.outcome == "pass" else None


def _on_this_save(
    saved: SavedCopy, tests: TestsOnTree | None, rules: TestRules | None
) -> bool:
    # A result on another tree says nothing of this one, even an older
    # save's that later changes have made stale. One under other rules may
    # have passed what these rules fail, such as a path now protected.
    if tests is None or tests.tree != saved.tree:
        return False
    return rules is not None and tests.rules_hash == rules_hash(rules)


def _tests_words(
    saved: SavedCopy, tests: TestsOnTree | None, rules: TestRules | None
) -> str:
    if tests is None or not _on_this_save(saved, tests, rules):
        return NO_TESTS
    said = f"Tests: {tests.outcome} on this snapshot"
    if not tests.started:
        return f"{said}: {RULE_BROKEN}"
    missed = _missed_words(tests)
    return f"{said}." if missed is None else f"{said}. {missed}"


def _missed_words(tests: TestsOnTree) -> str | None:
    if tests.missed is None:
        return None
    if tests.missed_files == 0:
        return "Every changed function line ran."
    # The paths are the agent's, so each is made one line, as outside
    # text is.
    named = "; ".join(one_line(entry) for entry in tests.missed)
    rest = tests.missed_files - len(tests.missed)
    if rest > 0:
        named += f"; {rest} more file" + ("" if rest == 1 else "s")
    return f"Changed lines no test ran: {named}."
