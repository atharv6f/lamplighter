"""The fold's cases for a step: one tool call, from its question to its result."""

import tomllib
from collections.abc import Sequence

import pytest

from lamplighter.app.connector_offers import FILES
from lamplighter.core.event_types import SCREEN_RESULT, TOOL_INTENT, TOOL_RESULT
from lamplighter.core.link import Folded, Outside, SessionFold, fold, new_fold
from lamplighter.core.link.marked_text import marked
from lamplighter.core.link.project_step import LABELS, REFUSED_BY_ITS_TOOL
from lamplighter.ports import Event, ToolCallPart
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_records import (
    ItemChange,
    Question,
    Run,
    RunChange,
    StepItem,
)
from tests.link.made_events import SESSION, Log, at

READ = ToolCallPart(id="call-1", name="read_file", arguments={"path": "notes.txt"})
EDIT = ToolCallPart(id="call-2", name="edit_file", arguments={"path": "notes.txt"})
HELP = ToolCallPart(id="call-3", name="explore", arguments={"ask": "Find it."})


def _replied(log: Log, *calls: ToolCallPart) -> tuple[SessionFold, int]:
    # A session whose run's newest reply made these calls, and its seq.
    state = new_fold(SESSION, Outside())
    for event in (log.started(), log.run(), log.asked_model()):
        state = fold(state, event).fold
    reply = log.replied(*calls)
    return fold(state, reply).fold, reply.seq


def _intent(log: Log, call: ToolCallPart, **more: JsonValue) -> Event:
    payload: JsonObject = {
        "call_id": call.id,
        "name": call.name,
        "action_class": "read",
        "outward": False,
        "seen_by_others": False,
        "decision": "allow",
        "rule_id": "allow_reads",
    }
    return log.in_run(TOOL_INTENT, {**payload, **more})


def _change_intent(log: Log, call: ToolCallPart, effect: int = 7) -> Event:
    return _intent(
        log,
        call,
        action_class="reversible_write",
        target="notes.txt",
        effect_id=effect,
        rule_id="allow_edits",
    )


def _result(log: Log, call: ToolCallPart, **more: JsonValue) -> Event:
    payload: JsonObject = {
        "call_id": call.id,
        "text": "Made-up output.",
        "is_error": False,
    }
    return log.in_run(TOOL_RESULT, {**payload, **more})


def _steps(folded: Folded) -> list[StepItem]:
    return [
        change.item
        for change in folded.changes
        if isinstance(change, ItemChange) and isinstance(change.item, StepItem)
    ]


def _step(folded: Folded) -> StepItem:
    (step,) = _steps(folded)
    return step


def _runs(folded: Folded) -> list[Run]:
    return [change.run for change in folded.changes if isinstance(change, RunChange)]


def _all(state: SessionFold, events: Sequence[Event]) -> Folded:
    folded = Folded(state, (), True)
    for event in events:
        folded = fold(folded.fold, event)
        assert folded.placed, event
    return folded


def test_a_read_starts_its_step_with_its_fixed_name_and_what_allowed_it() -> None:
    log = Log()
    state, seq = _replied(log, READ)
    folded = fold(state, _intent(log, READ))
    step = _step(folded)
    assert step.id == f"{SESSION}/{seq}/0"
    assert (step.tool, step.label, step.step) == ("read_file", "read_file", 1)
    assert (step.state, step.decision, step.rule) == ("running", "allow", "allow_reads")
    assert (step.action_class, step.target, step.ended_at) == ("read", None, None)
    # A read makes no change.
    assert [run.changes for run in _runs(folded)] == [0]


def test_a_closer_look_at_an_image_has_a_fixed_name() -> None:
    log = Log()
    call = ToolCallPart(id="call-1", name="zoom_image", arguments={"image": 1})
    state, _ = _replied(log, call)
    assert _step(fold(state, _intent(log, call))).label == "zoomed_image"


@pytest.mark.parametrize(
    ("outcome", "label"),
    [
        ("accepted", "remembered_fact"),
        ("quarantined", "held_fact"),
        ("rejected", "saved_no_fact"),
        # A failed save is told by its state.
        ("not_saved", "remembered_fact"),
    ],
)
def test_a_fact_not_in_use_is_never_said_to_be_remembered(
    outcome: str, label: str
) -> None:
    log = Log()
    call = ToolCallPart(id="call-1", name="remember", arguments={"text": "A fact."})
    state, _ = _replied(log, call)
    running = fold(state, _intent(log, call))
    assert _step(running).label == "remembered_fact"
    memory: JsonObject = {"item_id": None, "outcome": outcome}
    done = _step(fold(running.fold, _result(log, call, memory=memory)))
    assert (done.label, done.state) == (label, "done")


@pytest.mark.parametrize(
    ("tool", "arguments", "saved", "labels"),
    [
        (
            "make_artifact",
            {"type": "document"},
            None,
            ("asked_how_to_make", "asked_how_to_make"),
        ),
        (
            "make_artifact",
            {"type": "sheet", "title": "Trip", "text": "{}"},
            {"what": "made", "type": "sheet"},
            ("made_sheet", "made_sheet"),
        ),
        # The model named no type that there is.
        (
            "make_artifact",
            {"type": "song", "text": "La"},
            None,
            ("asked_how_to_make", "asked_how_to_make"),
        ),
        (
            "change_artifact",
            {"id": "a-1"},
            {"what": "changed", "type": "document"},
            ("changed_artifact", "changed_document"),
        ),
        ("change_artifact", {"id": "a-1"}, None, ("changed_artifact",) * 2),
        ("read_artifact", {"id": "a-1"}, None, ("read_artifact",) * 2),
        ("find_artifacts", {}, None, ("searched_artifacts",) * 2),
    ],
)
def test_a_call_about_an_artifact_is_named_by_its_type(
    tool: str,
    arguments: JsonObject,
    saved: JsonObject | None,
    labels: tuple[str, str],
) -> None:
    log = Log()
    call = ToolCallPart(id="call-1", name=tool, arguments=arguments)
    state, _ = _replied(log, call)
    running = fold(state, _intent(log, call))
    more = {} if saved is None else {"artifact": saved}
    done = _step(fold(running.fold, _result(log, call, **more)))
    assert (_step(running).label, done.label) == labels
    asked = _step(running).asked_for
    assert (asked and asked.text) == arguments.get("title")


def test_a_look_at_a_page_has_a_fixed_name() -> None:
    log = Log()
    asked: JsonObject = {"file": 1, "page": 2}
    call = ToolCallPart(id="call-1", name="look_at_page", arguments=asked)
    state, _ = _replied(log, call)
    assert _step(fold(state, _intent(log, call))).label == "looked_at_page"


def test_opening_any_account_has_one_fixed_name() -> None:
    # An account you add yourself has it too, whatever its server is called.
    for tool in ("open_github", "open_madeup"):
        log = Log()
        call = ToolCallPart(id="call-1", name=tool, arguments={})
        state, _ = _replied(log, call)
        assert _step(fold(state, _intent(log, call))).label == "opened_account"


def test_opening_a_folder_of_the_mac_is_not_opening_an_account() -> None:
    log = Log()
    asked: JsonObject = {"path": "~/Documents/made-up", "access": "read"}
    call = ToolCallPart(id="call-1", name="open_folder", arguments=asked)
    state, _ = _replied(log, call)
    assert _step(fold(state, _intent(log, call))).label == "asked_for_folder"


def test_a_tool_with_no_fixed_name_is_named_as_used() -> None:
    log = Log()
    call = ToolCallPart(id="call-1", name="made_up_server__lookup", arguments={})
    state, _ = _replied(log, call)
    assert _step(fold(state, _intent(log, call))).label == "used_tool"


def test_a_second_account_s_tool_has_the_name_of_its_app_s() -> None:
    log = Log()
    asked: JsonObject = {"query": "invoice"}
    call = ToolCallPart(id="call-1", name="gmail2__search_threads", arguments=asked)
    state, _ = _replied(log, call)
    step = _step(fold(state, _intent(log, call)))
    assert step.label == LABELS["gmail__search_threads"]
    assert step.asked_for is not None and step.asked_for.text == "invoice"


def test_each_named_tool_of_an_account_is_one_its_connector_file_offers() -> None:
    # The names are joined from the files the owner sets an account up with,
    # so a tool renamed there would lose its words without a sound.
    offered = {
        f"{path.stem}__{row['name']}"
        for path in FILES.glob("*.toml")
        for row in tomllib.loads(path.read_text())["tool"]
    }
    named = {tool for tool in LABELS if "__" in tool}
    assert named and named <= offered


def test_a_change_counts_once_and_names_its_target_as_the_models() -> None:
    log = Log()
    state, _ = _replied(log, EDIT)
    folded = _all(state, [_change_intent(log, EDIT), _result(log, EDIT)])
    step = _step(folded)
    assert (step.state, step.label, step.ended_at) == ("done", "edited_file", at(6))
    assert step.target is not None
    assert (step.target.text, step.target.source) == ("notes.txt", "model")
    assert folded.fold.run is not None and folded.fold.run.changes == 1
    assert folded.fold.changed[7] == step


def test_a_press_on_a_page_is_named_as_pressed() -> None:
    log = Log()
    press = ToolCallPart(id="call-5", name="browser_press", arguments={})
    state, _ = _replied(log, press)
    assert _step(fold(state, _intent(log, press))).label == "pressed_on_page"


@pytest.mark.parametrize(
    ("tool", "label"),
    [
        ("look_at_jobs", "looked_at_jobs"),
        ("look_at_use", "looked_at_use"),
        ("propose_job", "proposed_job"),
        ("change_job", "changed_job"),
        ("run_job", "ran_job"),
        ("propose_skill", "proposed_skill"),
        ("change_skill", "changed_skill"),
    ],
)
def test_what_a_chat_does_with_jobs_and_skills_has_a_name(
    tool: str, label: str
) -> None:
    # The app words its step, and its question, by this name.
    log = Log()
    call = ToolCallPart(id="call-4", name=tool, arguments={"job": "garden-notes"})
    state, _ = _replied(log, call)
    assert _step(fold(state, _intent(log, call))).label == label


@pytest.mark.parametrize("what", ["made", "changed"])
def test_a_step_says_which_artifact_it_saved(what: str) -> None:
    log = Log()
    call = ToolCallPart(id="call-4", name="make_artifact", arguments={"title": "Trip"})
    state, _ = _replied(log, call)
    state = fold(state, _intent(log, call)).fold
    assert _step(fold(state, _result(log, call))).artifact is None
    saved: JsonObject = {"id": "a-00000000000a", "version": 1, "what": what}
    step = _step(fold(state, _result(log, call, artifact=saved)))
    assert step.artifact == "a-00000000000a"


def test_a_command_is_named_as_run_and_its_work_folder_is_no_target() -> None:
    # A command's target is `.`, its work folder, which names nothing.
    log = Log()
    shell = ToolCallPart(id="call-4", name="shell", arguments={"command": "ls"})
    state, _ = _replied(log, shell)
    step = _step(fold(state, _intent(log, shell, target=".")))
    assert (step.tool, step.label, step.target) == ("shell", "ran_command", None)


@pytest.mark.parametrize(
    ("tool", "arguments", "asked_for"),
    [
        ("shell", {"command": "ls notes"}, "ls notes"),
        ("read_only_shell", {"command": "ls"}, "ls"),
        ("search_files", {"pattern": "unpaid", "path": "work"}, "unpaid"),
        ("recall", {"query": "coffee"}, "coffee"),
        ("run_job", {"job": "garden-notes"}, "garden-notes"),
        ("change_job", {"job": "garden-notes", "on": False}, "garden-notes"),
        ("look_at_jobs", {"job": "garden-notes"}, "garden-notes"),
        ("look_at_jobs", {}, None),
        ("propose_skill", {"name": "trip-plan", "body": "Plan."}, "trip-plan"),
        ("change_skill", {"skill": "trip-plan", "new": "Plan."}, "trip-plan"),
        ("web_search", {"query": "ferry times"}, "ferry times"),
        ("research_web", {"task": "Compare ferries"}, "Compare ferries"),
        ("search_chats", {"words": "ferry"}, "ferry"),
        ("read_chat", {"chat": "sess-b", "turn": 2}, "sess-b"),
        ("make_artifact", {"type": "page", "title": "Rent or buy"}, "Rent or buy"),
        ("find_artifacts", {"words": "rent"}, "rent"),
        # Its target says it already.
        ("read_file", {"path": "notes.txt"}, None),
        # A call the argument check refused may hold anything.
        ("shell", {"command": 3}, None),
        ("shell", {}, None),
        ("browser_press", {"element": "Submit"}, "Submit"),
        ("shell", None, None),
        ("gmail__search_threads", {"query": "from:sam"}, "from:sam"),
        ("gmail__create_draft", {"to": ["a@b.example"], "subject": "Hi"}, "Hi"),
        ("calendar__add_event", {"summary": "Dinner"}, "Dinner"),
        ("notion__search", {"query": "plans"}, "plans"),
        ("slack__search", {"query": "lunch"}, "lunch"),
    ],
)
def test_a_step_says_what_its_call_asked_for(
    tool: str, arguments: JsonObject | None, asked_for: str | None
) -> None:
    log = Log()
    # The second call of its reply, so its own arguments are read.
    call = ToolCallPart(id="call-4", name=tool, arguments=arguments)
    state, _ = _replied(log, READ, call)
    found = _step(fold(state, _intent(log, call))).asked_for
    assert (None if found is None else (found.text, found.source, found.cut)) == (
        None if asked_for is None else (asked_for, "model", False)
    )


def test_a_long_command_is_cut_in_its_step() -> None:
    log = Log()
    call = ToolCallPart(id="call-4", name="shell", arguments={"command": "x" * 201})
    state, _ = _replied(log, call)
    found = _step(fold(state, _intent(log, call))).asked_for
    assert found is not None and (found.text, found.cut) == ("x" * 200, True)


def test_a_step_that_was_asked_about_says_what_its_call_asked_for() -> None:
    log = Log()
    call = ToolCallPart(id="call-4", name="shell", arguments={"command": "rm notes"})
    state, seq = _replied(log, call)
    step = _step(fold(state, log.question(seq, call_id=call.id)))
    assert step.asked_for is not None and step.asked_for.text == "rm notes"


def test_an_intent_saved_again_after_a_restart_counts_its_change_once() -> None:
    # A process killed between the intent and the result finds its row still
    # intended on restart, and saves the intent once more.
    log = Log()
    state, _ = _replied(log, EDIT)
    folded = _all(state, [_change_intent(log, EDIT), _change_intent(log, EDIT)])
    assert folded.fold.run is not None and folded.fold.run.changes == 1


@pytest.mark.parametrize(
    ("more", "state"),
    [
        ({"is_error": True}, "failed"),
        ({"is_error": True, "harness": "interrupted"}, "unknown"),
        ({"is_error": True, "harness": "stopped"}, "unknown"),
        ({"is_error": True, "harness": "out_of_time"}, "unknown"),
        ({"is_error": True, "harness": "declined"}, "refused"),
        ({"is_error": True, "harness": "unknown_tool"}, "refused"),
        ({"is_error": True, "harness": "not_run"}, "skipped"),
        ({"is_error": True, "harness": "late_yes"}, "skipped"),
    ],
)
def test_a_result_ends_its_step_by_its_own_outcome(
    more: JsonObject, state: str
) -> None:
    log = Log()
    replied, _ = _replied(log, READ)
    folded = _all(replied, [_intent(log, READ), _result(log, READ, **more)])
    assert _step(folded).state == state


def test_a_refused_call_with_no_intent_is_a_refused_step_with_its_rule() -> None:
    log = Log()
    state, _ = _replied(log, EDIT)
    denied = _result(
        log,
        EDIT,
        is_error=True,
        harness="denied",
        decision="deny",
        rule_id="deny_secrets",
        reason="It touches a made-up secret.",
        target="made-up.txt",
    )
    step = _step(fold(state, denied))
    assert (step.state, step.decision, step.rule) == ("refused", "deny", "deny_secrets")
    # What it would have changed is the model's choice, kept from the result.
    assert step.target is not None
    assert (step.target.text, step.target.source) == ("made-up.txt", "model")
    assert (step.rule_reason.text, step.rule_reason.source) == (
        "It touches a made-up secret.",
        "harness",
    )
    # Its kind of change was never saved: it is shown as the most careful.
    assert step.action_class == "irreversible"


def test_a_call_the_run_never_reached_was_not_decided() -> None:
    log = Log()
    state, _ = _replied(log, READ)
    step = _step(fold(state, _result(log, READ, is_error=True, harness="not_run")))
    assert (step.state, step.decision) == ("skipped", "skipped")


def test_a_call_its_own_tool_refused_says_so_in_place_of_a_rule() -> None:
    log = Log()
    state, _ = _replied(log, EDIT)
    refused = _result(log, EDIT, text="Made-up refusal from the tool.", is_error=True)
    step = _step(fold(state, refused))
    assert (step.state, step.decision, step.rule) == ("failed", "skipped", "")
    assert (step.rule_reason.text, step.rule_reason.source) == (
        REFUSED_BY_ITS_TOOL,
        "harness",
    )


def test_a_question_makes_its_step_ask_and_its_yes_runs_it() -> None:
    log = Log()
    state, seq = _replied(log, EDIT)
    asked = fold(state, log.question(seq, call_id=EDIT.id))
    step = _step(asked)
    assert (step.state, step.decision, step.rule) == ("asking", "ask", "ask_put")
    assert step.rule_reason.text == "The rule ask_put asks for it."
    after_yes = _intent(
        log, EDIT, action_class="reversible_write", effect_id=7, approval_id="q1"
    )
    running = _step(fold(asked.fold, after_yes))
    assert (running.id, running.state, running.decision) == (step.id, "running", "ask")


def test_a_result_for_a_call_whose_question_is_open_ends_the_question() -> None:
    # The lane answers a call whose tool is gone before it looks at the
    # question: the question ends with its run's ending.
    log = Log()
    state, seq = _replied(log, EDIT)
    asked = fold(state, log.question(seq, call_id=EDIT.id)).fold
    folded = fold(asked, _result(log, EDIT, is_error=True, harness="unknown_tool"))
    (question,) = [
        change.item
        for change in folded.changes
        if isinstance(change, ItemChange) and isinstance(change.item, Question)
    ]
    assert (question.ending, question.answer_waiting) == ("run_ended", None)
    assert folded.fold.question is None
    assert _step(folded).state == "refused"


def test_outside_text_in_a_result_marks_its_step() -> None:
    log = Log()
    state, _ = _replied(log, READ)
    folded = _all(state, [_intent(log, READ), _result(log, READ, outside=True)])
    assert _step(folded).read_outside


def test_the_screen_flags_the_step_it_read_and_a_pass_changes_nothing() -> None:
    log = Log()
    state, _ = _replied(log, READ)
    done = _all(state, [_intent(log, READ), _result(log, READ, outside=True)]).fold
    passed = fold(
        done, log.in_run(SCREEN_RESULT, {"call_id": READ.id, "outcome": "pass"})
    )
    assert passed.placed and passed.changes == ()
    hit = fold(done, log.in_run(SCREEN_RESULT, {"call_id": READ.id, "outcome": "hit"}))
    assert _step(hit).flagged


def test_a_helper_call_names_the_helper_it_started() -> None:
    log = Log()
    state, _ = _replied(log, HELP)
    step = _step(fold(state, _intent(log, HELP, sub_run={"child": "sess-helper"})))
    assert step.helper == "sess-helper"


def test_an_event_of_a_call_no_reply_made_is_not_placed() -> None:
    log = Log()
    state, _ = _replied(log, READ)
    assert not fold(state, _intent(log, EDIT)).placed
    assert not fold(state, _result(log, EDIT)).placed


def test_a_new_reply_starts_its_own_steps() -> None:
    log = Log()
    state, _ = _replied(log, READ)
    state = _all(state, [_intent(log, READ), _result(log, READ)]).fold
    state = _all(state, [log.asked_model(), log.replied(EDIT)]).fold
    assert state.steps == {}
    assert not fold(state, _result(log, READ)).placed


def test_a_replys_first_step_holds_what_was_written_before_its_calls() -> None:
    log = Log()
    state, _ = _replied(log)
    state = _all(state, [log.replied(READ, EDIT, said="I'll read the notes.")]).fold
    first = fold(state, _intent(log, READ))
    assert _step(first).said == marked("I'll read the notes.", "model")
    second = fold(first.fold, _intent(log, EDIT))
    assert _step(second).said is None
    # The step keeps them to its end, and the next reply has its own.
    ended = fold(second.fold, _result(log, READ))
    assert _step(ended).said == marked("I'll read the notes.", "model")
    state = _all(ended.fold, [log.replied(READ, said="Now the rest.")]).fold
    asked = fold(state, _intent(log, READ))
    assert asked.fold.said == ("I'll read the notes.", "Now the rest.")


def test_a_step_that_was_asked_about_first_holds_the_words_too() -> None:
    log = Log()
    state, _ = _replied(log)
    reply = log.replied(EDIT, said="I'll fix the notes.")
    state = fold(state, reply).fold
    asked = fold(state, log.question(reply.seq, call_id=EDIT.id))
    assert _step(asked).said == marked("I'll fix the notes.", "model")
    # The run's words hold them once, also when the call runs after the yes.
    ran = fold(asked.fold, _intent(log, EDIT))
    assert _step(ran).said == marked("I'll fix the notes.", "model")
    assert ran.fold.said == ("I'll fix the notes.",)


def test_a_new_run_starts_with_no_words_of_the_last_one() -> None:
    log = Log()
    state, _ = _replied(log)
    state = fold(state, log.replied(READ, said="I'll read the notes.")).fold
    state = fold(state, _intent(log, READ)).fold
    assert state.said == ("I'll read the notes.",)
    assert fold(state, log.run("run-2")).fold.said == ()
