"""The fold's cases for a run: its start, its totals, its limit, verdict and end."""

import dataclasses
from dataclasses import replace

import pytest

from lamplighter.core import harness_texts
from lamplighter.core.asking import ASKED
from lamplighter.core.check_step import verdict_payload
from lamplighter.core.event_types import (
    CANCELLED,
    CHECK_VERDICT,
    COMPACTION,
    CONTEXT_TRIMMED,
    LIMIT_HIT,
    MODEL_REQUEST,
    ROUTE_DECIDED,
    RUN_SEEN,
    TOOL_RESULT,
    WORKSPACE_SAVED,
)
from lamplighter.core.link import Folded, Outside, SessionFold, fold, new_fold
from lamplighter.core.link.marked_text import marked
from lamplighter.core.run_summary import run_summary
from lamplighter.ports import (
    RUN_END,
    CheckOutcome,
    Event,
    Evidence,
    TestsOnTree,
    ToolCallPart,
    to_plain,
)
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_records import (
    ItemChange,
    JobEnding,
    JobName,
    MarkerItem,
    Run,
    RunChange,
    Session,
    SessionChange,
)
from lamplighter.ports.verdict import CheckVerdict
from tests.link.made_events import SESSION, Log, at


def _fold_all(events: list[Event], state: SessionFold | None = None) -> Folded:
    state = state or new_fold(SESSION, Outside())
    folded = Folded(state, (), True)
    for event in events:
        folded = fold(folded.fold, event)
        assert folded.placed, event.type
    return folded


def _run(folded: Folded) -> Run:
    assert folded.fold.run is not None
    return folded.fold.run


def _session(folded: Folded) -> Session:
    assert folded.fold.session is not None
    return folded.fold.session


def _end(log: Log, reason: str = "done", detail: str = "") -> Event:
    return log.in_run(RUN_END, {"reason": reason, "detail": detail, "second_look": []})


def test_a_run_start_makes_the_run_and_names_it_in_the_session() -> None:
    log = Log()
    folded = _fold_all([log.started(mode="ask"), log.run()])
    run, session = _run(folded), _session(folded)
    assert folded.changes == (RunChange(run=run), SessionChange(session=session))
    assert (run.id, run.session, run.state, run.started_at) == (
        "run-1",
        SESSION,
        "working",
        at(2),
    )
    assert (run.trigger, run.attempt, run.check, run.mode) == (
        "message",
        0,
        "claims",
        "ask",
    )
    assert (run.config, run.code_revision, run.kept_here) == (
        "c" * 64,
        "made-up-revision",
        False,
    )
    assert (run.totals, run.changes, run.can_undo, run.seen) == (None, 0, False, False)
    assert session.run == "run-1"


def _asked(log: Log, **told: JsonValue) -> Event:
    return log.in_run(MODEL_REQUEST, {"model": "made-up-1", **told})


def test_a_run_says_how_much_its_model_thinks_as_its_newest_call_was_told() -> None:
    log = Log()
    folded = _fold_all([log.started(), log.run()])
    assert _run(folded).thinking is None
    thinks = _fold_all([_asked(log, thinking="deep", effort="high")], folded.fold)
    assert _run(thinks).thinking == "deep"
    assert thinks.changes == (RunChange(run=_run(thinks)),)
    # The next call was told the same, so nobody is sent the run again.
    same = _fold_all([_asked(log, thinking="deep", effort="high")], thinks.fold)
    assert same.changes == ()
    # It moved to a model with no such choice.
    other = _fold_all([_asked(log)], same.fold)
    assert _run(other).thinking is None


def test_a_call_told_to_think_in_a_way_there_is_not_is_not_placed() -> None:
    log = Log()
    folded = _fold_all([log.started(), log.run()])
    assert not fold(folded.fold, _asked(log, thinking="made up")).placed


def test_a_run_kept_here_keeps_the_session_here_until_you_send_it_out() -> None:
    log = Log()
    kept = _fold_all([log.started(), log.run(kept_here=True), _end(log)])
    assert _session(kept).kept_here
    ended: JsonValue = {"reason": "done", "detail": "", "second_look": []}
    later = _fold_all(
        [log.run("run-2"), log.in_run(RUN_END, ended, run_id="run-2")], kept.fold
    )
    assert _session(later).kept_here and not _run(later).kept_here
    sent = _fold_all([log.sent_out(), log.run("run-3")], later.fold)
    assert not _session(sent).kept_here
    ended_too = log.in_run(RUN_END, ended, run_id="run-3")
    again = _fold_all([ended_too, log.run("run-4", kept_here=True)], sent.fold)
    assert _session(again).kept_here


def test_the_old_switch_on_keeps_a_session_and_off_sends_nothing_out() -> None:
    log = Log()
    on = _fold_all([log.started(), log.run(), _end(log), log.kept_here(True)])
    assert _session(on).kept_here and not _run(on).kept_here
    off = _fold_all([log.kept_here(False)], on.fold)
    assert _session(off).kept_here


@pytest.mark.parametrize(("mode", "kind"), [("code", "coding"), ("review", "review")])
def test_the_first_runs_copy_names_the_kind_of_session(mode: str, kind: str) -> None:
    log = Log()
    copy: JsonValue = {"workspace_id": "w1", "mode": mode, "tainted": False}
    session = _session(_fold_all([log.started(), log.run(workspace=copy)]))
    assert (session.session_kind, session.workspace) == (kind, "w1")


def test_only_the_first_run_names_the_kind() -> None:
    log = Log()
    copy: JsonValue = {"workspace_id": "w1", "mode": "code", "tainted": False}
    events = [log.started(), log.run(), _end(log), log.run("run-2", workspace=copy)]
    session = _session(_fold_all(events))
    assert (session.session_kind, session.workspace) == ("chat", None)


def test_a_jobs_copy_leaves_it_a_job() -> None:
    log = Log()
    copy: JsonValue = {"workspace_id": "w1", "mode": "code", "tainted": False}
    events = [log.started("jobs"), log.run(workspace=copy)]
    assert _session(_fold_all(events)).session_kind == "job"


@pytest.mark.parametrize(
    "more",
    [
        {"config_id": None},
        {"code_revision": 7},
        {"trigger": "made_up"},
        {"attempt": "0"},
        {"check": "claims"},
        {"check": {"hash": "h"}},
        {"kept_here": None},
    ],
)
def test_a_start_that_does_not_fit_is_not_placed(more: dict[str, JsonValue]) -> None:
    log = Log()
    state = _fold_all([log.started()]).fold
    event = log.run()
    event = replace(event, payload={**event.payload, **more})
    assert fold(state, event) == Folded(state, (), False)


def test_the_totals_are_the_day_reports_own_sums() -> None:
    log = Log()
    call = ToolCallPart(id="call-1", name="put", arguments={"name": "notes"})
    run_events = [
        log.run(),
        log.asked_model(),
        log.replied(call),
        log.in_run(TOOL_RESULT, {"call_id": "call-1", "text": "ok", "is_error": False}),
        log.asked_model("made-up-paid-model"),
        log.replied(),
    ]
    folded = _fold_all([log.started(), *run_events])
    totals = _run(folded).totals
    summary = run_summary(run_events)
    assert totals is not None and summary is not None
    assert (totals.steps, totals.tool_calls, totals.tokens_in, totals.tokens_out) == (
        2,
        1,
        30,
        10,
    )
    assert totals.tokens_cached == summary.tokens.read > 0
    assert totals.tokens_cache_written == summary.tokens.written > 0
    assert (totals.cost, totals.cost_at_least) == (60, 60)
    assert (
        totals.models
        == summary.models_called
        == (
            "made-up-model",
            "made-up-paid-model",
        )
    )
    assert folded.changes == (RunChange(run=_run(folded)),)


def _cache_saved(cost: int, with_no_cache: int) -> int | None:
    log = Log()
    reply = log.replied(cost=cost)
    reply = replace(
        reply, payload={**reply.payload, "cost_with_no_cache": with_no_cache}
    )
    totals = _run(_fold_all([log.started(), log.run(), reply])).totals
    assert totals is not None
    return totals.cache_saved


def test_the_totals_say_what_the_cache_saved() -> None:
    assert _cache_saved(30, 200) == 170
    # A first message stores more than it reuses.
    assert _cache_saved(30, 25) == -5


def test_a_run_that_cost_nothing_saved_nothing_to_tell() -> None:
    # The model on this Mac is free, so there is no saving to show.
    assert _cache_saved(0, 0) is None


def test_a_reply_with_no_price_leaves_the_cost_unknown() -> None:
    log = Log()
    events = [log.started(), log.run(), log.asked_model(), log.replied(cost=None)]
    totals = _run(_fold_all(events)).totals
    assert totals is not None
    assert (totals.cost, totals.cost_at_least) == (None, 0)


def _reported(log: Log, spent: int) -> Event:
    report = {"child": "made-up-child", "tokens": 10, "micro_dollars": spent}
    result = {"call_id": "call-1", "text": "A report.", "is_error": False}
    return log.in_run(TOOL_RESULT, {**result, "sub_run": report})


@pytest.mark.parametrize(("own", "cost"), [(30, 530), (None, None)])
def test_the_cost_holds_what_the_helpers_of_the_run_cost(
    own: int | None, cost: int | None
) -> None:
    log = Log()
    call = ToolCallPart(id="call-1", name="explore", arguments={"task": "Look."})
    events = [log.started(), log.run(), log.asked_model(), log.replied(call, cost=own)]
    totals = _run(_fold_all([*events, _reported(log, 500), _end(log)])).totals
    assert totals is not None
    assert (totals.cost, totals.cost_at_least) == (cost, (own or 0) + 500)


def test_a_move_up_shows_in_the_totals() -> None:
    log = Log()
    chose: dict[str, JsonValue] = {
        "route_id": "default",
        "model": "made-up-paid-model",
        "position": 1,
        "reason": "bad_reply",
        "kept_here": False,
        "size": None,
        "health": {},
    }
    events = [
        log.started(),
        log.run(),
        log.in_run(ROUTE_DECIDED, chose),
        log.asked_model("made-up-paid-model"),
        log.replied(),
    ]
    totals = _run(_fold_all(events)).totals
    assert totals is not None and totals.moved_up
    assert totals.took_over == "made-up-paid-model"


def test_an_event_of_another_run_or_after_the_end_is_not_placed() -> None:
    log = Log()
    state = _fold_all([log.started(), log.run()]).fold
    other = log.in_run(LIMIT_HIT, {"limit": "steps", "used": 3, "allowed": 3}, "run-9")
    assert fold(state, other) == Folded(state, (), False)
    ended = fold(state, _end(log)).fold
    late = log.in_run(LIMIT_HIT, {"limit": "steps", "used": 3, "allowed": 3})
    assert fold(ended, late) == Folded(ended, (), False)


def test_a_reply_that_does_not_fit_is_not_placed_and_not_summed() -> None:
    log = Log()
    state = _fold_all([log.started(), log.run()]).fold
    broken = replace(log.replied(), payload={"message": "not a message"})
    assert fold(state, broken) == Folded(state, (), False)


def test_the_limit_and_a_stop_are_set_on_the_run() -> None:
    log = Log()
    hit = log.in_run(LIMIT_HIT, {"limit": "steps", "used": 3, "allowed": 3})
    folded = _fold_all([log.started(), log.run(), hit])
    limit = _run(folded).limit
    assert limit is not None
    assert (limit.limit, limit.used, limit.allowed) == ("steps", 3, 3)
    stopped = _fold_all([log.in_run(CANCELLED, {})], folded.fold)
    assert _run(stopped).reason == "cancelled"


@pytest.mark.parametrize(
    "payload",
    [{"limit": 3, "used": 3, "allowed": 3}, {"limit": "steps", "used": "3"}],
)
def test_a_limit_that_does_not_fit_is_not_placed(
    payload: dict[str, JsonValue],
) -> None:
    log = Log()
    state = _fold_all([log.started(), log.run()]).fold
    assert fold(state, log.in_run(LIMIT_HIT, payload)) == Folded(state, (), False)


def _verdict(log: Log) -> Event:
    verdict = CheckVerdict(
        outcome="pass",
        strength="necessary_only",
        measured="none",
        evidence=(
            Evidence(kind="note", text="The reply's claims match the record."),
            Evidence(kind="output", text="made-up line\twith a tab", ref=None),
        ),
        check_id="tests",
        check_hash="b" * 64,
        tainted=True,
    )
    return log.in_run(CHECK_VERDICT, verdict_payload(verdict, 0, None))


def test_the_verdict_marks_the_checks_note_and_what_it_read() -> None:
    log = Log()
    verdict = _run(_fold_all([log.started(), log.run(), _verdict(log)])).verdict
    assert verdict is not None
    assert (verdict.outcome, verdict.strength, verdict.measured) == (
        "pass",
        "necessary_only",
        "none",
    )
    assert (verdict.check, verdict.check_hash, verdict.read_outside) == (
        "tests",
        "b" * 64,
        True,
    )
    note, output = verdict.evidence
    assert (note.evidence_kind, note.text.source) == ("note", "harness")
    assert (output.evidence_kind, output.text.source) == ("output", "outside")
    assert [unseen.start for unseen in output.text.unseen] == [12]


def test_a_run_that_ended_to_ask_you_has_no_verdict() -> None:
    # There was no work to check yet, so nothing may read as not confirmed.
    log = Log()
    state = _fold_all([log.started(), log.run(), _verdict(log)]).fold
    asked = _run(fold(state, _end(log, "done", ASKED)))
    assert asked.state == "ended" and asked.verdict is None
    assert _run(fold(state, _end(log, "done", ""))).verdict is not None


def test_a_verdict_that_does_not_fit_is_not_placed() -> None:
    log = Log()
    state = _fold_all([log.started(), log.run()]).fold
    broken = _verdict(log)
    broken = replace(broken, payload={**broken.payload, "outcome": "maybe"})
    assert fold(state, broken) == Folded(state, (), False)


def _tested(
    log: Log, tree: str, outcome: CheckOutcome, started: bool = True
) -> list[Event]:
    """Give a call that runs the tests, and its result on the files of `tree`."""
    missed = ("notes/search.py 41-44",)
    tests = TestsOnTree(tree, "r" * 64, outcome, started, missed, 1)
    payload: JsonObject = {
        "call_id": "call_a",
        "text": "Made up.",
        "is_error": False,
        "harness": None,
        "tests": to_plain(tests),
    }
    asked = log.replied(ToolCallPart(id="call_a", name="run_tests", arguments={}))
    return [asked, log.in_run(TOOL_RESULT, payload)]


def _copy_saved(log: Log, tree: str | None) -> Event:
    return log.in_run(WORKSPACE_SAVED, {"tree": tree})


@pytest.mark.parametrize(
    ("outcome", "said"),
    [
        ("pass", "Changed lines no test ran: notes/search.py 41-44."),
        # The lines no test ran are not why the tests did not pass.
        ("fail", None),
        ("unknown", None),
    ],
)
def test_the_tests_a_run_ran_on_the_copy_it_leaves_are_on_the_run(
    outcome: CheckOutcome, said: str | None
) -> None:
    log = Log()
    events = [log.started(), log.run(), *_tested(log, "t1", outcome)]
    saved = fold(_fold_all(events).fold, _copy_saved(log, "t1"))
    tests = _run(saved).tests
    assert tests is not None and tests.outcome == outcome
    if said is None:
        assert tests.said is None
    else:
        assert tests.said is not None
        assert (tests.said.text, tests.said.source) == (said, "harness")
    assert RunChange(run=_run(saved)) in saved.changes


def test_a_change_the_tests_do_not_allow_says_that_no_test_ran() -> None:
    log = Log()
    ran = _tested(log, "t1", "fail", started=False)
    events = [log.started(), log.run(), *ran, _copy_saved(log, "t1")]
    tests = _run(_fold_all(events)).tests
    assert tests is not None and tests.said is not None
    assert tests.said.text == (
        "The change breaks a rule of the tests check, so no test ran."
    )


def test_tests_of_other_files_than_the_run_leaves_are_not_on_it() -> None:
    log = Log()
    events = [log.started(), log.run(), *_tested(log, "t1", "pass")]
    # The run edits after its tests, or its last save could not be made.
    for tree in ("t2", None):
        saved = fold(_fold_all(events).fold, _copy_saved(log, tree))
        assert (_run(saved).tests, saved.changes) == (None, ())
    # Its newest tests count, and an edit after a save takes them away.
    again = [*events, _copy_saved(log, "t1"), _copy_saved(log, "t2")]
    assert _run(_fold_all(again)).tests is None


def test_the_tests_of_an_earlier_run_are_not_the_next_ones() -> None:
    log = Log()
    first = [log.started(), log.run(), *_tested(log, "t1", "pass")]
    then = [_copy_saved(log, "t1"), _end(log), log.run("run-2")]
    saved = log.in_run(WORKSPACE_SAVED, {"tree": "t1"}, run_id="run-2")
    folded = _fold_all([*first, *then, saved])
    assert _run(folded).tests is None


def test_an_end_saved_as_a_code_is_shown_in_words() -> None:
    log = Log()
    events = [log.started(), log.run(), log.asked_model()]
    folded = _fold_all([*events, _end(log, "limit", "daily_cap")])
    detail = _run(folded).detail
    assert detail is not None
    assert detail.text == "The run ended because the day's cap on use was reached."


def test_the_end_ends_the_run_and_sends_the_session() -> None:
    log = Log()
    events = [log.started(), log.run(), log.asked_model(), log.replied()]
    folded = _fold_all([*events, _end(log, "limit", "made_up_detail")])
    run, session = _run(folded), _session(folded)
    assert (run.state, run.ended_at, run.reason) == ("ended", at(5), "limit")
    assert run.detail is not None
    assert (run.detail.text, run.detail.source) == (
        "The run ended because it reached a limit.",
        "harness",
    )
    assert run.totals is not None and run.totals.steps == 1
    assert session.run == "run-1"
    assert folded.changes == (RunChange(run=run), SessionChange(session=session))


def test_the_end_gives_each_reason_for_a_second_look_its_line() -> None:
    log = Log()
    looks: list[JsonValue] = [
        {"reason": "after_repair"},
        {"reason": "step_refused", "step": f"{SESSION}/4/0"},
        {"reason": "first_after_change"},
        # A reason this code has no line for, and entries it cannot read.
        {"reason": "unlike_usual"},
        {"reason": "made_up"},
        "after_repair",
    ]
    end = log.in_run(RUN_END, {"reason": "done", "detail": "", "second_look": looks})
    run = _run(_fold_all([log.started(), log.run(attempt=2, trigger="repair"), end]))
    assert [
        (look.reason, look.line.text, look.line.source, look.step)
        for look in run.second_look
    ] == [
        ("after_repair", "Passed after 2 repairs.", "harness", None),
        (
            "step_refused",
            "A step was refused or not approved, and the run went on.",
            "harness",
            f"{SESSION}/4/0",
        ),
        (
            "first_after_change",
            "First run since the job, its check or the version in use changed.",
            "harness",
            None,
        ),
    ]


def test_the_end_gives_what_a_jobs_run_said_of_how_it_went() -> None:
    log = Log()
    said: JsonObject = {"ending": "could_not_finish", "headline": "No Gmail"}
    saved: JsonObject = {
        "reason": "done",
        "detail": "",
        "second_look": [],
        "job_ending": said,
    }
    end = log.in_run(RUN_END, saved)
    run = _run(_fold_all([log.started(), log.run(trigger="job"), end]))
    assert run.job_ending == JobEnding(
        ending="could_not_finish", headline=marked("No Gmail", "model")
    )


def test_the_end_gives_what_only_you_can_do_with_what_goes_wrong_or_neither() -> None:
    def ended(otherwise: str) -> JobEnding | None:
        log = Log()
        said: JsonObject = {
            "ending": "done",
            "headline": "School wrote",
            "user_must": "Sign the form",
            "otherwise": otherwise,
        }
        saved: JsonObject = {
            "reason": "done",
            "detail": "",
            "second_look": [],
            "job_ending": said,
        }
        end = log.in_run(RUN_END, saved)
        return _run(_fold_all([log.started(), log.run(trigger="job"), end])).job_ending

    whole = JobEnding(
        ending="done",
        headline=marked("School wrote", "model"),
        user_must=marked("Sign the form", "model"),
        otherwise=marked("Leo can't go", "model"),
    )
    assert ended("Leo can't go") == whole
    assert ended("") == dataclasses.replace(whole, user_must=None, otherwise=None)


def test_an_end_with_no_word_of_how_the_job_went_gives_none() -> None:
    log = Log()
    run = _run(_fold_all([log.started(), log.run(trigger="job"), _end(log)]))
    assert run.job_ending is None


def test_one_repair_is_counted_in_the_singular() -> None:
    log = Log()
    looks: list[JsonValue] = [{"reason": "after_repair"}]
    end = log.in_run(RUN_END, {"reason": "done", "detail": "", "second_look": looks})
    run = _run(_fold_all([log.started(), log.run(attempt=1, trigger="repair"), end]))
    assert [look.line.text for look in run.second_look] == ["Passed after 1 repair."]


def test_an_end_with_no_detail_has_none() -> None:
    log = Log()
    assert _run(_fold_all([log.started(), log.run(), _end(log)])).detail is None


def test_a_done_run_has_no_end_words_whatever_detail_was_saved() -> None:
    # Its reply says how it ended; there is no reason to put in words.
    log = Log()
    end = _end(log, "done", "made_up_detail")
    assert _run(_fold_all([log.started(), log.run(), end])).detail is None


@pytest.mark.parametrize(
    ("reason", "detail", "trouble"),
    [
        ("failed", "no_model", "no_model"),
        ("failed", "no_key", "no_key"),
        ("failed", "model_out_of_credit", "out_of_credit"),
        ("failed", "model_needs_user", "key_refused"),
        ("failed", "model_transient", "model_failed"),
        ("failed", "repeated_call", "model_failed"),
        ("failed", "reply_cut", "model_failed"),
        ("failed", "refused", None),
        ("failed", "config_changed", None),
        ("cancelled", "", None),
        ("limit", "steps", None),
    ],
)
def test_a_failed_run_says_what_kept_a_model_from_an_answer(
    reason: str, detail: str, trouble: str | None
) -> None:
    log = Log()
    run = _run(_fold_all([log.started(), log.run(), _end(log, reason, detail)]))
    assert run.trouble == trouble


@pytest.mark.parametrize(
    "payload", [{"reason": "made_up", "detail": ""}, {"reason": "done"}]
)
def test_an_end_that_does_not_fit_is_not_placed(payload: dict[str, JsonValue]) -> None:
    log = Log()
    state = _fold_all([log.started(), log.run()]).fold
    assert fold(state, log.in_run(RUN_END, payload)) == Folded(state, (), False)


def test_a_choice_of_model_alone_sends_the_runs_totals() -> None:
    log = Log()
    state = _fold_all([log.started(), log.run(), log.asked_model()]).fold
    chose = log.in_run(ROUTE_DECIDED, {"reason": "start", "model": "made-up-model"})
    folded = fold(state, chose)
    assert folded.changes == (RunChange(run=_run(folded)),)
    totals = _run(folded).totals
    assert totals is not None and totals.steps == 1


def test_a_run_says_when_it_first_had_a_model_to_call() -> None:
    log = Log()
    state = _fold_all([log.started(), log.run()]).fold
    assert state.run is not None and state.run.model_chosen_at is None
    chose = log.in_run(ROUTE_DECIDED, {"reason": "start", "model": "made-up-model"})
    moved = log.in_run(ROUTE_DECIDED, {"reason": "move_up", "model": "made-up-paid"})
    assert chose.at != moved.at
    assert _run(_fold_all([chose, moved], state)).model_chosen_at == chose.at


@pytest.mark.parametrize("more", [{"reason": []}, {"reason": None}, {"model": {}}])
def test_a_choice_that_does_not_fit_is_not_placed_nor_summed(
    more: dict[str, JsonValue],
) -> None:
    log = Log()
    state = _fold_all([log.started(), log.run()]).fold
    chose = log.in_run(ROUTE_DECIDED, {"reason": "start", "model": "m", **more})
    assert fold(state, chose) == Folded(state, (), False)
    assert _run(_fold_all([log.asked_model(), log.replied()], state)).totals


def test_a_summary_sends_the_runs_totals_and_marks_where_it_was_made() -> None:
    log = Log()
    state = _fold_all([log.started(), log.run()]).fold
    summary = replace(log.replied(), type=COMPACTION)
    summary = replace(summary, payload={**summary.payload, "cut": 3})
    folded = fold(state, summary)
    marker = MarkerItem(
        id=summary.event_id,
        run="run-1",
        at=summary.at,
        marker="context_shortened",
        line=marked(harness_texts.CONTEXT_SUMMED_UP, "harness"),
    )
    assert folded.changes == (
        RunChange(run=_run(folded)),
        ItemChange(session=SESSION, item=marker),
    )
    totals = _run(folded).totals
    assert totals is not None and totals.tokens_out == 5


def test_a_summary_that_failed_shortened_nothing_and_puts_no_mark() -> None:
    log = Log()
    state = _fold_all([log.started(), log.run()]).fold
    # A summary call that stopped to call a tool gave no summary.
    failed = log.replied(ToolCallPart(id="c1", name="wait", arguments={}))
    folded = fold(state, replace(failed, type=COMPACTION))
    assert folded.changes == (RunChange(run=_run(folded)),)


def test_a_trim_marks_the_place_where_older_results_were_cut_short() -> None:
    log = Log()
    state = _fold_all([log.started(), log.run()]).fold
    trim = log.in_run(CONTEXT_TRIMMED, {"upto": 3, "blobs": []})
    folded = fold(state, trim)
    assert folded.placed
    (change,) = folded.changes
    assert isinstance(change, ItemChange) and isinstance(change.item, MarkerItem)
    assert (change.item.id, change.item.run, change.item.marker) == (
        trim.event_id,
        "run-1",
        "context_shortened",
    )
    assert change.item.line.text == harness_texts.CONTEXT_TRIMMED


def test_the_end_counts_what_came_after_the_last_reply_and_the_skills() -> None:
    log = Log()
    load = ToolCallPart(id="call-1", name="load_skill", arguments={"name": "invoices"})
    result = {"call_id": "call-1", "text": "made-up skill", "is_error": False}
    events = [
        log.started(),
        log.run(),
        log.asked_model(),
        log.replied(load),
        log.in_run(TOOL_RESULT, result),
    ]
    before = _run(_fold_all(events)).totals
    assert before is not None and before.tool_calls == 0
    ended = _run(_fold_all([*events, _end(log)])).totals
    assert ended is not None
    assert (ended.tool_calls, ended.skills) == (1, ("invoices",))


def test_a_jobs_run_names_its_job_and_an_attempt_is_no_bool() -> None:
    log = Log()
    job = JobName(job="digest", kept_here=False, rehearsal=False)
    state = fold(new_fold(SESSION, Outside(job=job)), log.started("jobs")).fold
    assert _run(fold(state, log.run())).job == job
    flag = log.run()
    flag = replace(flag, payload={**flag.payload, "attempt": True})
    assert fold(state, flag) == Folded(state, (), False)


def _seen(log: Log, *runs: JsonValue) -> Event:
    return log.side(RUN_SEEN, {"session": SESSION, "runs": list(runs)})


def test_a_seen_mark_that_names_the_run_marks_it() -> None:
    log = Log()
    folded = _fold_all([log.started(), log.run(), _end(log), _seen(log, "run-1")])
    run = _run(folded)
    assert run.seen
    assert folded.changes == (RunChange(run=run),)


@pytest.mark.parametrize("runs", [("run-other",), (), (7,)])
def test_a_seen_mark_that_does_not_name_the_run_changes_nothing(
    runs: tuple[JsonValue, ...],
) -> None:
    log = Log()
    folded = _fold_all([log.started(), log.run(), _end(log)])
    marked = fold(folded.fold, _seen(log, *runs))
    assert not marked.placed
    assert not _run(folded).seen


def test_a_run_seen_already_is_not_marked_again() -> None:
    log = Log()
    folded = _fold_all([log.started(), log.run(), _seen(log, "run-1")])
    assert not fold(folded.fold, _seen(log, "run-1")).placed


@pytest.mark.parametrize(
    ("run_id", "runs"),
    [("7", [7]), ("run-7", {"run-7": True})],
)
def test_a_seen_mark_whose_runs_are_not_a_list_of_ids_marks_nothing(
    run_id: str, runs: JsonValue
) -> None:
    # A number is not the id written as text, and a map is not a list.
    log = Log()
    folded = _fold_all([log.started(), log.run(run_id)])
    mark = log.side(RUN_SEEN, {"session": SESSION, "runs": runs})
    assert not fold(folded.fold, mark).placed
