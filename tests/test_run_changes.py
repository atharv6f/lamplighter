"""Which rows of the effect ledger are the open run's changes, and what each says."""

import dataclasses

from lamplighter.core.attempts import Attempt
from lamplighter.core.run_changes import (
    change_of,
    changes_of_run,
    changes_to_judge,
)
from lamplighter.core.run_view import RunView, view_of
from lamplighter.ports import (
    Action,
    Effect,
    EffectResult,
    EffectState,
    Outcome,
    TextPart,
)
from tests.run_history import History, call
from tests.store_samples import DONE, FAILED, HAPPENED, action
from tests.test_attempts import verdict_of


def row(
    effect_id: int,
    made: Action,
    state: EffectState = "done",
    result: EffectResult | None = DONE,
    resolution: Outcome | None = None,
) -> Effect:
    return Effect(
        effect_id=effect_id,
        effect_key=made.effect_key,
        action=made,
        state=state,
        probe=None,
        undo=None,
        result=result,
        resolution=resolution,
        begun_at="2026-11-26T07:35:12.345Z",
        finished_at=None,
        resolved_at=None,
    )


def two_runs() -> tuple[RunView, int, int]:
    """An ended run with one reply of calls, then an open run with one."""
    history = History().start()
    old = history.step_with(call("call_a"))
    history.ran(call("call_a"))
    history.request()
    history.reply(TextPart(text="Done."))
    history.checked()
    history.ready()
    history.end()
    history.start(native_id="m2", run_id="run-2")
    new = history.step_with(call("call_b"))
    made = view_of(history.events)
    assert isinstance(made, RunView), made
    return made, old.seq, new.seq


def test_a_change_of_the_run_is_a_row_of_its_replies_that_is_not_a_read() -> None:
    view, old, new = two_runs()
    rows = [
        row(4, action(reply_seq=new, call_index=1)),
        row(1, action(reply_seq=old)),
        row(2, dataclasses.replace(action(reply_seq=new), action_class="read")),
        row(3, action(reply_seq=new)),
    ]
    changes = changes_of_run(view, rows)
    assert [change.effect_id for change in changes] == [3, 4]
    assert changes[0].arguments == rows[3].action.args != {}


def test_a_change_says_whether_it_happened_by_the_row_s_state() -> None:
    made = action()
    assert change_of(row(1, made)).happened is True
    assert change_of(row(1, made, "undone")).happened is True
    assert change_of(row(1, made, "failed", FAILED)).happened is False
    assert change_of(row(1, made, "intended", None)).happened is None
    assert change_of(row(1, made, "unknown")).happened is None
    settled = row(1, made, "resolved", resolution=HAPPENED)
    assert change_of(settled).happened is True
    assert change_of(row(1, made, "resolved")).happened is None


def test_a_change_holds_the_tool_s_error_mark_and_a_command_its_line() -> None:
    marked = EffectResult(outcome="done", output={"is_error": True})
    written = change_of(row(1, action(), result=marked))
    assert (written.is_error, written.group, written.command) == (
        True,
        "file:notes.txt",
        None,
    )
    assert change_of(row(1, action())).is_error is False
    shell = dataclasses.replace(
        action(), tool="shell", target=".", args={"command": "ls"}
    )
    ran = change_of(row(1, shell))
    assert (ran.group, ran.command, ran.target) == ("shell:ls", "ls", ".")


def test_a_repair_is_judged_with_what_earlier_attempts_left_standing() -> None:
    view, old, new = two_runs()
    attempt = Attempt(0, 1, frozenset({old}), verdict_of("fail"), "One.")
    repair = dataclasses.replace(view, earlier=(attempt,))
    marked = EffectResult(outcome="done", output={"is_error": True})
    earlier = action(reply_seq=old)
    rows = [
        row(1, earlier),
        row(2, earlier, "failed", FAILED),
        row(3, earlier, "unknown"),
        row(4, earlier, "undone"),
        row(5, earlier, result=marked),
        # The repair's own failure is judged, as any run's is.
        row(6, action(reply_seq=new), "failed", FAILED),
    ]
    judged = changes_to_judge(repair, rows)
    assert [change.effect_id for change in judged] == [1, 6]
    assert [change.effect_id for change in changes_to_judge(view, rows)] == [6]
