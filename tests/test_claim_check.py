"""The claim check: each row of its table, its groups, and its cap on evidence."""

from lamplighter.core.claim_check import CHANGED_NOTHING, change_name, claim_check
from lamplighter.ports import (
    CLAIMS,
    CLAIMS_CHECK_HASH,
    Change,
    EffectState,
    JobResult,
    verdict_problems,
)

_STATES: dict[bool | None, EffectState] = {
    True: "done",
    False: "failed",
    None: "unknown",
}


def change(
    effect_id: int,
    target: str = "notes/a.md",
    happened: bool | None = True,
    is_error: bool = False,
    tool: str = "write_file",
    command: str | None = None,
) -> Change:
    group = f"shell:{command}" if tool == "shell" else target
    return Change(
        effect_id=effect_id,
        tool=tool,
        target=target,
        group=group,
        state=_STATES[happened],
        happened=happened,
        is_error=is_error,
        command=command,
    )


def command(effect_id: int, line: str, happened: bool | None = True) -> Change:
    return change(effect_id, ".", happened, is_error=True, tool="shell", command=line)


def result(*changes: Change) -> JobResult:
    return JobResult(
        session_id="s-1",
        run_id="r-1",
        reply="I wrote the notes.",
        changes=changes,
        reads=(),
        job_id=None,
        attempt=0,
    )


def texts(changes: tuple[Change, ...]) -> list[str]:
    return [item.text for item in claim_check(result(*changes)).evidence]


def test_a_run_that_changed_nothing_passes() -> None:
    verdict = claim_check(result())
    assert verdict.outcome == "pass"
    assert [item.text for item in verdict.evidence] == [CHANGED_NOTHING]


def test_its_verdict_is_the_claim_check_necessary_only_and_untainted() -> None:
    verdict = claim_check(result(change(1)))
    assert (verdict.check_id, verdict.check_hash) == (CLAIMS, CLAIMS_CHECK_HASH)
    assert (verdict.strength, verdict.measured, verdict.tainted) == (
        "necessary_only",
        "none",
        False,
    )
    assert verdict_problems(verdict) == []


def test_changes_that_happened_pass_and_are_counted_by_group() -> None:
    one = claim_check(result(change(1)))
    assert (one.outcome, one.evidence[0].text) == ("pass", "1 change, and it happened.")
    two = claim_check(result(change(1), change(2), change(3, "notes/b.md")))
    assert (two.outcome, two.evidence[0].text) == (
        "pass",
        "2 changes, and each happened.",
    )


def test_a_change_that_did_not_happen_fails() -> None:
    verdict = claim_check(result(change(1), change(2, "notes/b.md", happened=False)))
    assert verdict.outcome == "fail"
    assert [(item.kind, item.text, item.ref) for item in verdict.evidence] == [
        ("value", "write_file notes/b.md: it did not happen.", "2")
    ]


def test_a_file_tool_that_reported_an_error_fails() -> None:
    changes = (change(4, is_error=True, tool="edit_file"),)
    assert claim_check(result(*changes)).outcome == "fail"
    assert texts(changes) == ["edit_file notes/a.md: it ran and reported an error."]


def test_a_change_whose_outcome_is_not_known_is_unknown() -> None:
    changes = (change(1), change(2, "notes/b.md", happened=None))
    assert claim_check(result(*changes)).outcome == "unknown"
    assert texts(changes) == ["write_file notes/b.md: its outcome is not known."]


def test_a_failure_outranks_an_unknown() -> None:
    changes = (
        change(1, "notes/a.md", happened=None),
        change(2, "notes/b.md", happened=False),
    )
    verdict = claim_check(result(*changes))
    assert verdict.outcome == "fail"
    assert texts(changes) == ["write_file notes/b.md: it did not happen."]


def test_only_the_last_change_of_each_group_counts() -> None:
    # A write that failed and was then made again is a change that happened.
    fixed = claim_check(result(change(1, happened=False), change(2)))
    assert fixed.outcome == "pass"
    # A write that failed after a good one is a fail.
    broken = claim_check(result(change(1), change(2, happened=False)))
    assert broken.outcome == "fail"


def test_a_failed_write_is_not_hidden_by_a_later_command() -> None:
    changes = (change(1, happened=False), command(2, "ls"))
    assert claim_check(result(*changes)).outcome == "fail"


def test_a_command_that_exits_one_is_not_a_fail() -> None:
    verdict = claim_check(result(command(1, "grep -q done notes/a.md")))
    assert verdict.outcome == "pass"


def test_commands_are_grouped_by_their_line_not_by_their_target() -> None:
    # Both target the whole folder. Grouped by `.`, the second would hide
    # the first, which did not happen.
    changes = (command(1, "mkdir out", happened=False), command(2, "ls"))
    verdict = claim_check(result(*changes))
    assert verdict.outcome == "fail"
    assert texts(changes) == ['shell "mkdir out": it did not happen.']


def test_a_skill_or_a_job_is_named_by_the_name_you_know_it_by() -> None:
    made = change(1, "skill:short-letters", happened=False, tool="propose_skill")
    job = change(2, "job:morning-list", happened=False, tool="change_job")
    assert texts((made, job)) == [
        "the skill short-letters: it did not happen.",
        "the job morning-list: it did not happen.",
    ]
    # A file of such a name is a file.
    assert texts((change(3, "job:a", happened=False),)) == [
        "write_file job:a: it did not happen."
    ]


def test_a_long_command_line_is_named_cut_to_two_hundred_characters() -> None:
    line = "echo " + "x" * 300
    named = change_name(command(1, line))
    assert named == f'shell "{line[:200]}..."'


def test_fifty_items_are_kept_and_fifty_one_become_forty_nine_and_a_count() -> None:
    fifty = tuple(change(n, f"f{n}", happened=False) for n in range(1, 51))
    assert len(claim_check(result(*fifty)).evidence) == 50
    assert claim_check(result(*fifty)).evidence[-1].kind == "value"
    fifty_one = tuple(change(n, f"f{n}", happened=False) for n in range(1, 52))
    verdict = claim_check(result(*fifty_one))
    assert len(verdict.evidence) == 50
    assert (verdict.evidence[-1].kind, verdict.evidence[-1].text) == (
        "note",
        "and 2 more",
    )
    assert verdict_problems(verdict) == []
