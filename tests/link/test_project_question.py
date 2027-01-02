"""The fold's cases for a question: its asking, an answer that waits, its end."""

from dataclasses import replace

import pytest

from lamplighter.core import Account
from lamplighter.core.account_picks import saved_pick
from lamplighter.core.event_types import (
    ACCOUNT_PICKED,
    ANSWER_SAVED,
    APPROVAL_EXPIRED,
    APPROVAL_SUPERSEDED,
)
from lamplighter.core.link import Folded, Outside, SessionFold, fold, new_fold
from lamplighter.core.pick_account import PickRule
from lamplighter.ports import (
    ANSWER_NOT_TAKEN,
    APPROVAL_ANSWERED,
    RUN_END,
    Event,
    ToolCallPart,
    job_json,
)
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_records import (
    GoesTo,
    ItemChange,
    JobName,
    Question,
    Run,
    RunChange,
    Session,
    SessionChange,
    StepItem,
    WaitingAnswer,
)
from scripts.made_up_jobs import jobs_in
from tests.link.made_events import SESSION, Log, at

CALL = ToolCallPart(
    id="call-1",
    name="put",
    arguments={
        "name": "notes",
        "lines": 3,
        "tags": ["a", "b"],
        "seconds": 1.5,
        "filter": {"Größe": 1},
    },
)
OTHER = ToolCallPart(id="call-2", name="wait", arguments={"seconds": 1})
REPOS = None


def _asking(log: Log, channel: str = "telegram") -> tuple[SessionFold, int]:
    # A session whose run's newest reply made two calls. Gives its fold and
    # the reply's seq.
    state = new_fold(SESSION, Outside())
    for event in (log.started(channel), log.run(), log.asked_model()):
        state = fold(state, event).fold
    reply = log.replied(CALL, OTHER)
    return fold(state, reply).fold, reply.seq


def _asked(log: Log, **more: JsonValue) -> Folded:
    state, seq = _asking(log)
    event = log.question(seq)
    return fold(state, replace(event, payload={**event.payload, **more}))


def _question(folded: Folded) -> Question:
    [question] = [
        change.item
        for change in folded.changes
        if isinstance(change, ItemChange) and isinstance(change.item, Question)
    ]
    return question


def _run(folded: Folded) -> Run:
    assert folded.fold.run is not None
    return folded.fold.run


def _session(folded: Folded) -> Session:
    assert folded.fold.session is not None
    return folded.fold.session


def test_a_question_is_written_from_its_call_and_its_event() -> None:
    log = Log()
    folded = _asked(log)
    question = _question(folded)
    assert (question.id, question.session, question.run) == ("q1", SESSION, "run-1")
    assert question.step == f"{SESSION}/4/0"
    assert (question.at, question.expires_at) == (at(5), at(59))
    assert (question.tool, question.action_class, question.outward) == (
        "put",
        "reversible_write",
        False,
    )
    assert [(a.name, a.value.text, a.value.source) for a in question.arguments] == [
        ("name", "notes", "model"),
        ("lines", "3", "model"),
        ("tags", '["a","b"]', "model"),
        ("seconds", "1.5", "model"),
        ("filter", '{"Größe":1}', "model"),
    ]
    assert (question.level, question.why_strong, question.can_undo) == (
        "press",
        None,
        True,
    )
    assert (question.summary.text, question.summary.source) == (
        "put asks for your yes.",
        "harness",
    )
    assert (question.rule, question.rule_reason.source) == ("ask_put", "harness")
    assert (question.shown, question.asked_on) == ("a" * 64, "phone")
    assert (question.accepts, question.sign, question.code) == ((), None, None)
    assert (question.ending, question.answer_waiting) == (None, None)


def test_a_question_is_named_by_what_its_call_would_do_and_touch() -> None:
    log = Log()
    question = _question(_asked(log, target="notes/plan.txt"))
    # `put` has no fixed name of its own, so a client shows the tool.
    assert question.label == "used_tool"
    assert question.target is not None
    assert (question.target.text, question.target.source) == ("notes/plan.txt", "model")


def test_a_job_s_question_and_step_name_the_job_alone() -> None:
    log = Log()
    state = new_fold(SESSION, Outside())
    change = ToolCallPart(id="call-1", name="change_job", arguments={"job": "tea"})
    for event in (log.started(), log.run(), log.asked_model(), log.replied(change)):
        state = fold(state, event).fold
    asked = log.question(state.reply.seq if state.reply else 0, target="job:tea")
    folded = fold(state, asked)
    target = _question(folded).target
    assert target is not None and target.text == "tea"
    assert folded.fold.steps[0].target == target


def test_a_built_in_tool_s_question_has_its_fixed_name() -> None:
    log = Log()
    state = new_fold(SESSION, Outside())
    write = ToolCallPart(id="call-1", name="write_file", arguments={"path": "a.txt"})
    for event in (log.started(), log.run(), log.asked_model(), log.replied(write)):
        state = fold(state, event).fold
    asked = log.question(state.reply.seq if state.reply else 0, target="a.txt")
    question = _question(fold(state, asked))
    assert question.label == "wrote_file"


def test_a_question_whose_call_names_nothing_or_was_saved_before_has_no_target() -> (
    None
):
    log = Log()
    assert _question(_asked(log, target=".")).target is None
    assert _question(_asked(Log())).target is None


def test_a_question_s_step_shows_what_it_would_touch_while_it_asks() -> None:
    log = Log()
    folded = _asked(log, target="notes/plan.txt")
    [step] = [
        change.item
        for change in folded.changes
        if isinstance(change, ItemChange) and isinstance(change.item, StepItem)
    ]
    assert step.target is not None and step.target.text == "notes/plan.txt"


def test_a_question_for_two_calls_shows_both_and_both_steps_ask() -> None:
    also: list[JsonValue] = [
        {
            "call_index": 1,
            "call_id": "call-2",
            "action_hash": "b" * 64,
            "action_class": "irreversible",
            "outward": True,
            "target": "one second",
            "rule_id": "ask_wait",
            "reason": "It waits.",
        }
    ]
    folded = _asked(Log(), also=also, card_hash="c" * 64)
    question = _question(folded)
    assert question.shown == "c" * 64
    assert question.also is not None
    [other] = question.also
    assert (other.step, other.tool) == (f"{SESSION}/4/1", "wait")
    assert (other.can_undo, other.outward) == (False, True)
    assert other.target is not None and other.target.text == "one second"
    assert [(a.name, a.value.text) for a in other.arguments] == [("seconds", "1")]
    steps = [
        change.item
        for change in folded.changes
        if isinstance(change, ItemChange) and isinstance(change.item, StepItem)
    ]
    assert [(step.id, step.state) for step in steps] == [
        (f"{SESSION}/4/0", "asking"),
        (f"{SESSION}/4/1", "asking"),
    ]
    # Each says the rule that asked about it, and not the first one's.
    first, second = steps
    assert (second.rule, second.rule_reason.text) == ("ask_wait", "It waits.")
    assert first.rule == question.rule != second.rule


@pytest.mark.parametrize(
    "also",
    ["none", ["none"], [{"call_index": 1, "call_id": "another"}]],
)
def test_a_question_whose_other_call_does_not_read_is_not_placed(
    also: JsonValue,
) -> None:
    state, seq = _asking(Log())
    event = Log().question(seq)
    payload = {**event.payload, "also": also, "card_hash": "c" * 64}
    assert fold(state, replace(event, payload=payload)).placed is False


def test_a_question_makes_its_run_ask_and_names_it_in_the_session() -> None:
    folded = _asked(Log())
    question, run, session = _question(folded), _run(folded), _session(folded)
    assert folded.fold.question == question
    assert (run.state, session.question) == ("asking", "q1")
    step = folded.changes[1]
    assert isinstance(step, ItemChange) and isinstance(step.item, StepItem)
    assert folded.changes == (
        ItemChange(session=SESSION, item=question),
        step,
        RunChange(run=run),
        SessionChange(session=session),
    )


def test_a_question_names_its_call_by_its_place_in_the_reply() -> None:
    log = Log()
    state, seq = _asking(log)
    question = _question(fold(state, log.question(seq, call_index=1, call_id="call-2")))
    assert (question.tool, question.step) == ("wait", f"{SESSION}/{seq}/1")


@pytest.mark.parametrize(
    ("reason", "class_", "can_undo"),
    [
        ("cannot_undo", "irreversible", False),
        ("outside_text", "external_message", False),
        ("standing_change", "reversible_write", True),
    ],
)
def test_a_question_that_needs_its_code_is_strong(
    reason: str, class_: str, can_undo: bool
) -> None:
    question = _question(_asked(Log(), code_reason=reason, action_class=class_))
    assert (question.level, question.why_strong, question.can_undo) == (
        "strong",
        reason,
        can_undo,
    )


def test_a_question_saved_before_its_kind_was_is_shown_as_the_most_careful() -> None:
    question = _question(_asked(Log(), action_class=None, outward=None))
    assert (question.action_class, question.outward, question.can_undo) == (
        "irreversible",
        True,
        False,
    )


def test_each_change_says_whether_others_would_see_it() -> None:
    draft: JsonObject = {
        "call_index": 1,
        "call_id": "call-2",
        "action_hash": "b" * 64,
        "action_class": "irreversible",
        "outward": True,
        "seen_by_others": False,
        "target": "one second",
        "rule_id": "ask_wait",
        "reason": "It waits.",
    }
    question = _question(_asked(Log(), seen_by_others=True, also=[draft]))
    assert question.also is not None
    assert (question.seen_by_others, question.also[0].seen_by_others) == (True, False)
    assert _question(_asked(Log())).seen_by_others is None


def test_a_question_names_where_each_change_goes_in_words_from_outside() -> None:
    second: JsonObject = {
        "call_index": 1,
        "call_id": "call-2",
        "action_hash": "b" * 64,
        "action_class": "external_message",
        "outward": True,
        "seen_by_others": True,
        "target": "one second",
        "rule_id": "ask_wait",
        "reason": "It waits.",
        "goes_to": {"id": "C2", "name": None},
    }
    first: JsonObject = {"id": "C1", "name": "#lau\u200bnch"}
    question = _question(_asked(Log(), goes_to=first, also=[second]))
    assert question.goes_to is not None and question.goes_to.name is not None
    assert question.goes_to.id == "C1"
    assert question.goes_to.name.source == "outside"
    assert question.goes_to.name.unseen
    assert question.also is not None
    assert question.also[0].goes_to == GoesTo(id="C2", name=None)
    assert _question(_asked(Log())).goes_to is None


def test_a_question_whose_call_is_not_found_is_not_placed() -> None:
    log = Log()
    state, seq = _asking(log)
    for event in (log.question(seq, call_index=2), log.question(seq - 1)):
        assert fold(state, event) == Folded(state, (), False)


@pytest.mark.parametrize(
    "more",
    [
        {"approval_id": None},
        {"summary": 3},
        {"code_reason": "made_up"},
        {"action_class": "made_up"},
        {"outward": "no"},
        {"call_index": "0"},
        {"call_index": False},
        {"reply_seq": 4.0},
        {"call_id": "call-2"},
    ],
)
def test_a_question_that_does_not_fit_is_not_placed(more: dict[str, JsonValue]) -> None:
    log = Log()
    state, seq = _asking(log)
    event = log.question(seq)
    event = replace(event, payload={**event.payload, **more})
    assert fold(state, event) == Folded(state, (), False)


def _answer(log: Log, answer: str = "yes", **more: JsonValue) -> Event:
    payload: dict[str, JsonValue] = {
        "approval_id": "q1",
        "answer": answer,
        "answered_by": "you",
        "channel": "telegram",
        "unexpected": False,
        "proof": None,
    }
    return log.in_run(APPROVAL_ANSWERED, {**payload, **more})


def test_an_answer_ends_the_question_and_frees_the_session() -> None:
    log = Log()
    asked = _asked(log)
    folded = fold(asked.fold, _answer(log, channel="mac"))
    question, run, session = _question(folded), _run(folded), _session(folded)
    assert (question.ending, question.ended_at, question.ended_on) == (
        "yes",
        at(6),
        "mac",
    )
    assert (question.answered_with, question.answered_key) == (None, None)
    assert (run.state, session.question, folded.fold.question) == (
        "working",
        None,
        None,
    )
    assert folded.changes == (
        ItemChange(session=SESSION, item=question),
        RunChange(run=run),
        SessionChange(session=session),
    )


@pytest.mark.parametrize(
    ("answer", "unexpected", "ending"),
    [("no", False, "no"), ("no", True, "unexpected"), ("yes", False, "yes")],
)
def test_the_answer_names_how_the_question_ended(
    answer: str, unexpected: bool, ending: str
) -> None:
    log = Log()
    asked = _asked(log)
    folded = fold(asked.fold, _answer(log, answer, unexpected=unexpected))
    assert _question(folded).ending == ending


def test_an_answer_saved_before_answers_named_a_channel_came_from_the_start() -> None:
    log = Log()
    asked = _asked(log)
    assert _question(fold(asked.fold, _answer(log, channel=None))).ended_on == "phone"


def test_a_signed_yes_keeps_its_proof_and_key() -> None:
    log = Log()
    asked = _asked(log, code_reason="cannot_undo", action_class="irreversible")
    proof: JsonValue = {
        "kind": "signature",
        "key": "key-1",
        "signature": "made-up",
        "signed_text": "made-up",
    }
    question = _question(fold(asked.fold, _answer(log, proof=proof)))
    assert (question.answered_with, question.answered_key) == ("signature", "key-1")


def test_a_no_keeps_no_proof() -> None:
    log = Log()
    asked = _asked(log)
    proof: JsonValue = {"kind": "presence", "by": "touch_id"}
    question = _question(fold(asked.fold, _answer(log, "no", proof=proof)))
    assert question.answered_with is None


@pytest.mark.parametrize(
    ("kind", "ending"),
    [(APPROVAL_EXPIRED, "expired"), (APPROVAL_SUPERSEDED, "set_aside")],
)
def test_an_ending_with_no_answer_names_no_place(kind: str, ending: str) -> None:
    log = Log()
    asked = _asked(log)
    question = _question(fold(asked.fold, log.in_run(kind, {"approval_id": "q1"})))
    assert (question.ending, question.ended_on) == (ending, None)


def test_the_runs_end_ends_its_open_question_and_the_run_stays_ended() -> None:
    log = Log()
    asked = _asked(log)
    end = log.in_run(RUN_END, {"reason": "failed", "detail": "", "second_look": []})
    folded = fold(asked.fold, end)
    question, run, session = _question(folded), _run(folded), _session(folded)
    assert (question.ending, question.ended_on) == ("run_ended", None)
    assert (run.state, session.question) == ("ended", None)
    assert folded.changes == (
        RunChange(run=run),
        ItemChange(session=SESSION, item=question),
        SessionChange(session=session),
    )


def test_an_ending_of_a_question_that_is_not_open_changes_nothing() -> None:
    log = Log()
    asked = _asked(log)
    for event in (
        _answer(log, approval_id="q9"),
        log.in_run(APPROVAL_EXPIRED, {"approval_id": "q9"}),
        log.in_run(APPROVAL_SUPERSEDED, {"approval_id": "q9"}),
    ):
        folded = fold(asked.fold, event)
        assert (folded.placed, folded.changes) == (True, ())
        assert folded.fold.question == asked.fold.question


@pytest.mark.parametrize(
    "more", [{"answer": "maybe"}, {"unexpected": None}, {"channel": 3}]
)
def test_an_answer_that_does_not_fit_is_not_placed(more: dict[str, JsonValue]) -> None:
    log = Log()
    asked = _asked(log)
    event = _answer(log)
    event = replace(event, payload={**event.payload, **more})
    assert fold(asked.fold, event) == Folded(asked.fold, (), False)


def test_an_ending_clears_an_answer_that_was_waiting() -> None:
    log = Log()
    asked = _asked(log)
    question = asked.fold.question
    assert question is not None
    waiting = WaitingAnswer(answer="yes", at=at(6))
    state = replace(asked.fold, question=replace(question, answer_waiting=waiting))
    ended = fold(state, log.in_run(APPROVAL_EXPIRED, {"approval_id": "q1"}))
    assert _question(ended).answer_waiting is None


@pytest.mark.parametrize(
    ("more", "ending"),
    [
        ({"by": "run_end"}, "run_ended"),
        ({"by": "message"}, "set_aside"),
        ({}, "set_aside"),
    ],
)
def test_a_closing_names_whether_a_message_or_the_runs_end_closed_it(
    more: dict[str, JsonValue], ending: str
) -> None:
    log = Log()
    asked = _asked(log)
    closing = log.in_run(APPROVAL_SUPERSEDED, {"approval_id": "q1", **more})
    assert _question(fold(asked.fold, closing)).ending == ending


def test_a_closing_by_something_else_is_not_placed() -> None:
    log = Log()
    asked = _asked(log)
    closing = log.in_run(APPROVAL_SUPERSEDED, {"approval_id": "q1", "by": "made_up"})
    assert fold(asked.fold, closing) == Folded(asked.fold, (), False)


def test_an_answer_the_harness_gave_itself_names_no_place() -> None:
    log = Log()
    asked = _asked(log)
    answer = _answer(log, "no", channel=None, answered_by="bench")
    assert _question(fold(asked.fold, answer)).ended_on is None


def test_a_question_cannot_name_a_call_of_an_earlier_run() -> None:
    log = Log()
    state, seq = _asking(log)
    end = log.in_run(RUN_END, {"reason": "done", "detail": "", "second_look": []})
    state = fold(fold(state, end).fold, log.run("run-2")).fold
    asked = log.question(seq)
    asked = replace(asked, run_id="run-2")
    assert fold(state, asked) == Folded(state, (), False)


def test_a_jobs_or_helpers_question_names_its_job_or_parent() -> None:
    log = Log()
    job = JobName(job="digest", kept_here=False, rehearsal=False)
    parent: JsonValue = {"session_id": "p" * 64, "run_id": "r", "intent_seq": 3}
    state = new_fold(SESSION, Outside(job=job, place="mac"))
    for event in (log.started("sub_run", parent=parent), log.run(), log.asked_model()):
        state = fold(state, event).fold
    reply = log.replied(CALL)
    state = fold(state, reply).fold
    question = _question(fold(state, log.question(reply.seq)))
    assert (question.job, question.parent) == (job, "p" * 64)
    assert _run(Folded(state, (), True)).job == job


(MADE_UP_JOB,) = jobs_in(
    'zone = "Pacific/Auckland"\n\n[[jobs]]\nid = "evening-walk"\n'
    'times = ["18:00"]\nbrief = "Remind me to walk."\ncheck = "walk-said"\n'
    'wake_test = "walk-due"\n'
)


def _whole(**scripts: JsonValue) -> JsonObject:
    # What the job tool's plan shows of a made-up job, as the question saves it.
    return {"job": job_json(MADE_UP_JOB), **scripts}


def test_a_question_that_sets_up_a_job_shows_the_job_whole() -> None:
    whole = _whole(check="grep -q walk out.txt\n", first_look="test -e due\n")
    question = _question(_asked(Log(), whole=whole, code_reason="standing_change"))
    draft = question.proposes_job
    assert draft is not None
    # Its yes saves it, so it is drafted under the question's id and hash.
    assert (draft.draft, draft.draft_hash, draft.level) == ("q1", "a" * 64, "strong")
    assert (draft.from_chat, draft.made_at, draft.replaces) == (SESSION, at(5), None)
    assert (draft.job.id, draft.job.zone, draft.job.check) == (
        "evening-walk",
        "Pacific/Auckland",
        "walk-said",
    )
    # Counted from when it was asked, 22:00 in Auckland: 18:00 there next day.
    assert draft.job.next_due == "2026-12-02T05:00:00.000Z"
    assert draft.check_text is not None and draft.first_look_script is not None
    assert draft.check_text.text == "grep -q walk out.txt\n"
    assert draft.first_look_script.text == "test -e due\n"
    assert draft.page is None
    # Never tried on planted answers before it is saved.
    assert (draft.planted, draft.strength, draft.changed) == ((), None, ())


def test_a_question_that_changes_a_job_shows_the_job_as_it_is_too() -> None:
    before = _whole(check=None)["job"]
    assert isinstance(before, str)
    after = before.replace("18:00", "19:30").replace("to walk", "to walk far")
    whole: JsonObject = {"job": after, "replaces": before, "page": "Training log"}
    question = _question(_asked(Log(), whole=whole))
    draft = question.proposes_job
    assert draft is not None and draft.before is not None
    assert (draft.before.times, draft.job.times) == (("18:00",), ("19:30",))
    assert draft.before.brief.text == "Remind me to walk."
    assert draft.changed == ("brief", "times")
    assert draft.page == "Training log"
    assert draft.replaces == draft.before.job_hash != draft.job.job_hash


def test_a_job_with_no_scripts_shows_none_and_other_questions_set_up_none() -> None:
    draft = _question(_asked(Log(), whole=_whole(check=None))).proposes_job
    assert draft is not None and draft.level == "press"
    assert (draft.check_text, draft.first_look_script) == (None, None)
    assert _question(_asked(Log())).proposes_job is None
    # A saved whole that is not a job's is not shown as one.
    for whole in ("job", {"check": "x"}, {**_whole(), "check": 3}):
        assert _question(_asked(Log(), whole=whole)).proposes_job is None


# An answer saved from the app: it waits, and how the wait ends.

PRESS = "press-event-1"


def _saved(log: Log, **more: JsonValue) -> Event:
    payload: JsonObject = {
        "session": SESSION,
        "approval_id": "q1",
        "answer": "yes",
        "channel": "mac",
        "press": PRESS,
    }
    return log.side(ANSWER_SAVED, {**payload, **more})


def _waiting(log: Log) -> Folded:
    return fold(_asked(log).fold, _saved(log))


def _open(folded: Folded) -> Question:
    assert folded.fold.question is not None
    return folded.fold.question


def test_a_saved_answer_waits_on_the_open_question() -> None:
    log = Log()
    folded = _waiting(log)
    question = _open(folded)
    assert question.answer_waiting == WaitingAnswer(answer="yes", at=at(6))
    assert question.ending is None
    assert folded.fold.waiting_press == PRESS
    assert folded.changes == (ItemChange(session=SESSION, item=question),)


def test_an_answer_saved_for_a_question_that_is_not_open_changes_nothing() -> None:
    log = Log()
    asked = _asked(log)
    folded = fold(asked.fold, _saved(log, approval_id="q9"))
    assert (folded.placed, folded.changes) == (True, ())
    assert folded.fold == asked.fold


@pytest.mark.parametrize(
    "more",
    [{"answer": "maybe"}, {"press": None}, {"session": "o" * 64}],
)
def test_an_answer_saved_that_does_not_fit_is_not_placed(
    more: dict[str, JsonValue],
) -> None:
    log = Log()
    asked = _asked(log)
    assert not fold(asked.fold, _saved(log, **more)).placed


def test_the_answer_taken_ends_the_question_and_the_wait() -> None:
    log = Log()
    waiting = _waiting(log)
    payload: JsonObject = {
        "approval_id": "q1",
        "answer": "yes",
        "answered_by": "you",
        "channel": "mac",
        "unexpected": False,
        "proof": None,
    }
    ended = fold(waiting.fold, log.in_run(APPROVAL_ANSWERED, payload))
    question = _question(ended)
    assert (question.ending, question.answer_waiting) == ("yes", None)
    assert ended.fold.waiting_press is None


def test_a_question_that_ran_out_first_ends_and_its_wait_with_it() -> None:
    log = Log()
    ended = fold(
        _waiting(log).fold, log.in_run(APPROVAL_EXPIRED, {"approval_id": "q1"})
    )
    assert _question(ended).answer_waiting is None
    assert ended.fold.waiting_press is None


def _not_taken(log: Log, event_id: str) -> Event:
    payload: JsonObject = {"approval_id": "q1", "reason": "no_proof"}
    event = log.in_run(ANSWER_NOT_TAKEN, payload)
    return replace(event, event_id=event_id)


def test_the_press_used_up_unanswered_clears_the_wait_and_the_question_stays_open() -> (
    None
):
    log = Log()
    cleared = fold(_waiting(log).fold, _not_taken(log, PRESS))
    question = _open(cleared)
    assert (question.ending, question.answer_waiting) == (None, None)
    assert cleared.fold.waiting_press is None
    assert cleared.changes == (ItemChange(session=SESSION, item=question),)


def test_another_message_used_up_leaves_the_wait() -> None:
    log = Log()
    waiting = _waiting(log)
    folded = fold(waiting.fold, _not_taken(log, "another-press"))
    assert folded.changes == ()
    assert _open(folded).answer_waiting == WaitingAnswer(answer="yes", at=at(6))


def _picked(log: Log, rule: PickRule, account: str | None, *, several: bool) -> Event:
    whose = Account("gmail2", "gmail", "Gmail", "Work", "sam@halyard.example")
    pick = saved_pick(CALL.id, whose, rule, several=several, asked_as=CALL.id)
    return log.in_run(ACCOUNT_PICKED, {**pick, "account": account})


@pytest.mark.parametrize(
    ("rule", "several", "why"),
    [
        ("people", True, "people"),
        ("named", True, "named"),
        # There is nothing to say of the one account there is, nor of a tool
        # a job was given by name.
        ("main", False, None),
        ("given", True, None),
    ],
)
def test_a_question_names_the_account_its_call_goes_to_and_why(
    rule: PickRule, several: bool, why: str | None
) -> None:
    log = Log()
    state, seq = _asking(log)
    state = fold(state, _picked(log, rule, "gmail2", several=several)).fold
    account = _question(fold(state, log.question(seq))).account
    assert account is not None
    assert (account.id, account.app, account.name, account.address) == (
        "gmail2",
        "Gmail",
        "Work",
        "sam@halyard.example",
    )
    assert account.why == why


def test_a_question_about_no_account_names_none() -> None:
    assert _question(_asked(Log())).account is None
    log = Log()
    state, seq = _asking(log)
    # The other call's account is not this one's, nor is one of an older reply.
    other = _picked(log, "main", "gmail2", several=True)
    state = fold(
        state, replace(other, payload={**other.payload, "call_id": OTHER.id})
    ).fold
    assert _question(fold(state, log.question(seq))).account is None
