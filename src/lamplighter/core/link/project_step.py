"""The fold's cases for a step: one tool call of a run, from its question to its result.

A step is made by the first event of its call: the question put for it,
its saved intent, or its result when the harness answered the call
without running it. Its id names the reply's seq and the call's place in
the reply, so it is the same from the question to the result. Every word
of a step comes from the saved call and the harness's fixed names, never
from the model's account of what it did.
"""

from collections.abc import Mapping, Sequence
from dataclasses import replace

from lamplighter.core.accounts import (
    full_name,
    is_connector_name,
    server_of,
    tool_of,
)
from lamplighter.core.answered_calls import as_it_ran
from lamplighter.core.connector_grant import opens_account
from lamplighter.core.link.artifact_steps import artifact_label, saved_artifact_label
from lamplighter.core.link.marked_text import marked
from lamplighter.core.link.own_pages import page_links
from lamplighter.core.link.project_choice import asked_or_handed
from lamplighter.core.link.project_use import use_counted
from lamplighter.core.link.question_end import end_question
from lamplighter.core.link.session_fold import Folded, NewestReply, SessionFold
from lamplighter.core.progress_text import steps_in
from lamplighter.ports import Event, LeftOut, ToolCallPart, from_stored
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject, JsonValue

# Why a call its own tool refused, before any question, did not run. No
# rule decided it, and the tool's own words are in its result.
REFUSED_BY_ITS_TOOL = "Its tool refused it before you were asked. Its result says why."

# The fixed name of what a call of each tool did, which a client turns into
# its own words: the built-in tools, and those of the mail, calendar, notes
# and message accounts, by the names their connector files give them. A tool
# with no name of its own gets `used_tool`, and a client that knows no name
# shows the tool.
LABELS = {
    "search_files": "searched_files",
    "read_file": "read_file",
    "zoom_image": "zoomed_image",
    "look_at_page": "looked_at_page",
    "edit_file": "edited_file",
    "write_file": "wrote_file",
    "web_fetch": "read_web_page",
    "web_search": "searched_web",
    "research_web": "researched_web",
    "search_chats": "searched_chats",
    "look_at_lamplighter": "looked_at_lamplighter",
    "change_lamplighter": "changed_lamplighter",
    "ask_you": "asked_you",
    "hand_over": "handed_over",
    "read_chat": "read_chat",
    "shell": "ran_command",
    "read_only_shell": "ran_command",
    "read_output": "read_output",
    "read_pages": "read_web_pages",
    "explore": "looked_into",
    "review_change": "reviewed_change",
    "run_tests": "ran_tests",
    "push_branch": "pushed_branch",
    "load_skill": "loaded_skill",
    "remember": "remembered_fact",
    "recall": "recalled_facts",
    "forget": "forgot_fact",
    "look_at_jobs": "looked_at_jobs",
    "look_at_use": "looked_at_use",
    "propose_job": "proposed_job",
    "change_job": "changed_job",
    "offer_from_now_on": "offered_from_now_on",
    "set_up_check": "set_up_check",
    "change_check": "changed_check",
    "set_reminder": "set_reminder",
    "run_job": "ran_job",
    "propose_skill": "proposed_skill",
    "change_skill": "changed_skill",
    "open_folder": "asked_for_folder",
    "browser_press": "pressed_on_page",
    "gmail__search_threads": "searched_mail",
    "gmail__get_thread": "read_email",
    "gmail__get_message": "read_email",
    "gmail__create_draft": "saved_email_draft",
    "gmail__draft_with_sheet": "saved_email_draft",
    "gmail__send_email": "sent_email",
    "gmail__send_file": "sent_email",
    "gmail__star": "starred_email",
    "calendar__list_events": "checked_calendar",
    "calendar__get_event": "checked_calendar",
    "calendar__suggest_time": "checked_calendar",
    "calendar__add_event": "added_event",
    "drive__save_copy": "saved_drive_copy",
    "notion__search": "searched_notion",
    "notion__fetch": "read_notion_page",
    "notion__create_page": "added_notion_page",
    "slack__search": "searched_slack",
    "slack__read_channel": "read_slack",
    "slack__read_thread": "read_slack",
    "slack__save_draft": "saved_slack_draft",
    "slack__send_message": "sent_slack_message",
}
OTHER_LABEL = "used_tool"
# Every account has a tool of its own that opens it.
OPENED_ACCOUNT = "opened_account"
# The argument that says what a call asked for, for a tool whose target does
# not say it.
_ASKED_FOR = {
    "search_files": "pattern",
    "shell": "command",
    "read_only_shell": "command",
    "read_pages": "task",
    "explore": "task",
    "web_search": "query",
    "ask_you": "question",
    "hand_over": "what",
    "research_web": "task",
    "search_chats": "words",
    "look_at_lamplighter": "page",
    # A chat's id, which the app turns into its title.
    "read_chat": "chat",
    "browser_press": "element",
    "load_skill": "name",
    "make_artifact": "title",
    "find_artifacts": "words",
    "remember": "text",
    "recall": "query",
    "look_at_jobs": "job",
    "change_job": "job",
    "offer_from_now_on": "words",
    "set_up_check": "name",
    "change_check": "check",
    "run_job": "job",
    "propose_skill": "name",
    "change_skill": "skill",
    "gmail__search_threads": "query",
    "gmail__create_draft": "subject",
    "gmail__draft_with_sheet": "subject",
    "gmail__send_email": "subject",
    "gmail__send_file": "subject",
    "drive__save_copy": "title",
    "calendar__add_event": "summary",
    "notion__search": "query",
    "slack__search": "query",
}
# What a call to `remember` did, when it didn't put its fact in use: the fact
# waits for your yes on the Memory page, or none was saved.
_NOT_IN_USE = {"quarantined": "held_fact", "rejected": "saved_no_fact"}
# Enough for a step's one line. The step in full holds every argument whole.
_ASKED_FOR_CHARS = 200
# The target of a call that names nothing in particular, as a command does:
# it works in the work folder.
_NAMES_NOTHING = "."

# The state of a call the harness answered itself, by what it wrote. A
# call cut off or stopped may have run: only the action ledger knows.
_HARNESS_STATES: dict[str, records.StepState] = {
    "interrupted": "unknown",
    "stopped": "unknown",
    "out_of_time": "unknown",
    "not_run": "skipped",
    "shadow_skipped": "skipped",
    "late_yes": "skipped",
    "put_aside": "skipped",
}

# A call saved before its kind of change was known is shown as the most
# careful kind: a change that cannot be undone. Only a refused call that
# no question was put for has none saved.
_UNKNOWN_CLASS: records.ActionClass = "irreversible"


def steps_asked(
    fold: SessionFold, question: records.Question, rules: Sequence[tuple[str, str]]
) -> tuple[SessionFold, tuple[records.StepItem, ...]]:
    """Make or update the steps a question is put for, in the state `asking`.

    `rules` are the rule that asked about each, and its reason.

    The question's own case calls this, so they change in one event.
    """
    steps: list[records.StepItem] = []
    all_asked = (question, *(question.also or ()))
    for asked, (rule, reason) in zip(all_asked, rules, strict=True):
        place = int(asked.step.rsplit("/", 1)[1])
        step = fold.steps.get(place) or _new_step(
            fold, asked.step, asked.tool, question.at, asked.action_class
        )
        step = replace(
            step,
            state="asking",
            decision="ask",
            rule=rule,
            rule_reason=marked(reason, "harness"),
            outward=asked.outward,
            action_class=asked.action_class,
            target=asked.target,
        )
        fold = _with_step(fold, place, step)
        steps.append(step)
    return fold, tuple(steps)


def tool_intent(fold: SessionFold, event: Event) -> Folded | None:
    """Make or update the step as it starts, with what the rules decided.

    A change it begins has a row in the action ledger, which counts as one
    of the run's changes.
    """
    found = _call_of(fold, event)
    payload = event.payload
    action_class = payload.get("action_class")
    if found is None or action_class not in records.ACTION_CLASS_VALUES:
        return None
    place, call_name, run = found
    effect, outward = payload.get("effect_id"), payload.get("outward", False)
    rule = payload.get("rule_id")
    if not isinstance(outward, bool) or not isinstance(rule, str):
        return None
    if effect is not None and not _whole(effect):
        return None
    known = fold.steps.get(place)
    step = known or _new_step(
        fold, _step_id(fold, place), call_name, event.at, action_class
    )
    if payload.get("ran") is not None:
        step = _as_you_changed_it(fold, place, payload, step)
    step = replace(
        step,
        state="running",
        decision="ask" if "approval_id" in payload else "allow",
        rule=rule,
        action_class=action_class,
        outward=outward,
        target=step_target(payload.get("target")),
        helper=_helper(payload.get("sub_run")),
    )
    changed = fold.changed
    if isinstance(effect, int) and effect not in changed:
        run = replace(run, changes=run.changes + 1)
        changed = {**changed, effect: step}
    moved = replace(_with_step(fold, place, step), run=run, changed=changed)
    changes = (
        records.ItemChange(session=fold.session_id, item=step),
        records.RunChange(run=run),
    )
    return Folded(moved, changes, True)


def tool_result(fold: SessionFold, event: Event) -> Folded | None:
    """End the step with its state, from the result's own outcome.

    A result the lane wrote for a call whose question is still open, as
    for a call whose tool is gone, ends that question with its run's
    ending: the call will not run, and the owner's answer is not needed.
    """
    found = _call_of(fold, event)
    payload = event.payload
    is_error, harness = payload.get("is_error"), payload.get("harness")
    if found is None or not isinstance(is_error, bool):
        return None
    if harness is not None and not isinstance(harness, str):
        return None
    place, call_name, _ = found
    known = fold.steps.get(place)
    step = known or _refused_step(fold, place, call_name, event)
    if step is None:
        return None
    step = replace(
        step,
        artifact=_artifact(payload.get("artifact")),
        state=_state_of(harness, is_error),
        label=saved_artifact_label(payload.get("artifact"))
        or _label_once_done(step, payload.get("memory")),
        ended_at=event.at,
        read_outside=payload.get("outside") is True or payload.get("tainted") is True,
        left_out=_left_out(payload.get("left_out")),
        pages=page_links(payload.get("pages")),
    )
    moved = _with_step(fold, place, step)
    moved = replace(moved, changed=_with_changed(moved.changed, step))
    if payload.get("undo_kept") is True:
        rows = {row for row, kept in moved.changed.items() if kept.id == step.id}
        moved = replace(moved, undo_kept=moved.undo_kept | rows)
    changes: list[records.Change] = [
        records.ItemChange(session=fold.session_id, item=step)
    ]
    question = moved.question
    if question is not None and question.step == step.id:
        closed = end_question(moved, "run_ended", event.at)
        moved = closed.fold
        changes.extend(closed.changes)
    folded = asked_or_handed(Folded(moved, tuple(changes), True), event)
    return use_counted(folded, event)


def _left_out(saved: JsonValue) -> tuple[records.LeftOutThing, ...] | None:
    if not isinstance(saved, list):
        return None
    things = (from_stored(LeftOut, each) for each in saved)
    return tuple(
        records.LeftOutThing(
            kind=thing.kind,
            id=thing.id,
            # A name may have come from outside, whoever gave it.
            title=marked(thing.title, "outside"),
        )
        for thing in things
    )


def screen_result(fold: SessionFold, event: Event) -> Folded | None:
    """Mark the step whose result the screen flagged as a likely instruction.

    A result the screen passed changes nothing that is shown.
    """
    call_id, outcome = event.payload.get("call_id"), event.payload.get("outcome")
    if not isinstance(call_id, str) or not isinstance(outcome, str):
        return None
    place = _place_of(fold.reply, call_id)
    step = None if place is None else fold.steps.get(place)
    if place is None or step is None:
        return None
    if outcome != "hit":
        return Folded(fold, (), True)
    step = replace(step, flagged=True)
    moved = replace(fold, steps={**fold.steps, place: step})
    moved = replace(moved, changed=_with_changed(moved.changed, step))
    change = records.ItemChange(session=fold.session_id, item=step)
    return Folded(moved, (change,), True)


def _call_of(fold: SessionFold, event: Event) -> tuple[int, str, records.Run] | None:
    # The call an event of the open run names: its place in the newest
    # reply, its tool, and the run.
    run, call_id = fold.run, event.payload.get("call_id")
    if run is None or run.state == "ended" or event.run_id != run.id:
        return None
    if not isinstance(call_id, str):
        return None
    place = _place_of(fold.reply, call_id)
    if place is None or fold.reply is None:
        return None
    return place, fold.reply.calls[place].name, run


def _place_of(reply: NewestReply | None, call_id: str) -> int | None:
    if reply is None:
        return None
    for place, call in enumerate(reply.calls):
        if call.id == call_id:
            return place
    return None


def _with_step(fold: SessionFold, place: int, step: records.StepItem) -> SessionFold:
    # The words a new step holds are kept with the run's, once.
    is_new = place not in fold.steps
    said = (*fold.said, step.said.text) if is_new and step.said else fold.said
    return replace(fold, steps={**fold.steps, place: step}, said=said)


def _step_id(fold: SessionFold, place: int) -> str:
    reply = fold.reply
    if reply is None:
        raise ValueError("a step belongs to a reply")
    return f"{fold.session_id}/{reply.seq}/{place}"


def _new_step(
    fold: SessionFold,
    step_id: str,
    tool: str,
    at: str,
    action_class: records.ActionClass,
) -> records.StepItem:
    run = fold.run
    if run is None:
        raise ValueError("a step belongs to a run")
    call = _call_at(fold, step_id)
    return records.StepItem(
        id=step_id,
        run=run.id,
        at=at,
        step=steps_in(fold.run_events),
        tool=tool,
        label=_label(tool, call),
        asked_for=_asked_for(call),
        action_class=action_class,
        outward=False,
        decision="skipped",
        rule="",
        rule_reason=marked("", "harness"),
        state="running",
        read_outside=False,
        flagged=False,
        said=_said(fold),
    )


def _as_you_changed_it(
    fold: SessionFold, place: int, intent: JsonObject, step: records.StepItem
) -> records.StepItem:
    # You changed the call before your yes, so the step says what ran.
    if fold.reply is None:
        raise ValueError("a step belongs to a reply")
    ran = as_it_ran(fold.reply.calls[place], intent)
    return replace(
        step,
        tool=ran.name,
        label=_label(ran.name, ran),
        asked_for=_asked_for(ran),
        changed=True,
    )


def _said(fold: SessionFold) -> records.MarkedText | None:
    # The first step of a reply holds the reply's words for all of its calls.
    if fold.steps or fold.reply is None or not fold.reply.said:
        return None
    return marked(fold.reply.said, "model")


def _refused_step(
    fold: SessionFold, place: int, tool: str, event: Event
) -> records.StepItem | None:
    # The step of a call answered with no question and no intent: refused
    # by a rule, never reached, or refused by its own tool before any
    # question. Its kind of change is not saved, so it is shown as the
    # most careful. A refusal keeps what the call would have touched; a
    # result saved before it did has none.
    payload = event.payload
    decision, rule, reason = (
        payload.get(key) for key in ("decision", "rule_id", "reason")
    )
    if decision is not None and decision not in records.DECISION_VALUES:
        return None
    if decision is None and payload.get("harness") is None:
        # No rule decided it, so none has a reason to give. The tool's own
        # words are in the result, which this says to read.
        reason = REFUSED_BY_ITS_TOOL
    step = _new_step(fold, _step_id(fold, place), tool, event.at, _UNKNOWN_CLASS)
    return replace(
        step,
        decision="skipped" if decision is None else decision,
        rule=rule if isinstance(rule, str) else "",
        rule_reason=marked(reason if isinstance(reason, str) else "", "harness"),
        target=step_target(payload.get("target")),
    )


def _state_of(harness: str | None, is_error: bool) -> records.StepState:
    # A result the tool gave says whether it failed. One the harness wrote
    # says why the call did not run, or that its outcome is not known.
    if harness is None:
        return "failed" if is_error else "done"
    return _HARNESS_STATES.get(harness, "refused")


def _with_changed(
    changed: Mapping[int, records.StepItem], step: records.StepItem
) -> dict[int, records.StepItem]:
    # The step of a change is kept by its ledger row as it now is.
    return {
        effect: step if kept.id == step.id else kept for effect, kept in changed.items()
    }


def _label_once_done(step: records.StepItem, memory: JsonValue) -> str:
    outcome = memory.get("outcome") if isinstance(memory, dict) else None
    return _NOT_IN_USE.get(str(outcome), step.label)


def _artifact(saved: JsonValue) -> str | None:
    found = saved.get("id") if isinstance(saved, dict) else None
    return found if isinstance(found, str) else None


def step_label(tool: str) -> str:
    """Give the fixed name of what a call of the tool does."""
    if opens_account(tool):
        return OPENED_ACCOUNT
    return LABELS.get(_by_its_app(tool), OTHER_LABEL)


def _by_its_app(tool: str) -> str:
    # The tools above are named by their app, which is an account's id without
    # its number.
    if not is_connector_name(tool):
        return tool
    return full_name(server_of(tool).rstrip("0123456789"), tool_of(tool))


def step_target(target: JsonValue) -> records.MarkedText | None:
    """Give what a call touches as a step shows it, or None when it names nothing.

    The model chose what a call touches, so its target is the model's. A
    command, and a tool that names nothing in particular, give `.`: the
    work folder, which tells you nothing, so no target is shown.
    """
    if not isinstance(target, str) or target == _NAMES_NOTHING:
        return None
    return marked(target, "model")


def _call_at(fold: SessionFold, step_id: str) -> ToolCallPart:
    if fold.reply is None:
        raise ValueError("a step belongs to a reply")
    return fold.reply.calls[int(step_id.rsplit("/", 1)[1])]


def _label(tool: str, call: ToolCallPart) -> str:
    return artifact_label(tool, call.arguments or {}) or step_label(tool)


def _asked_for(call: ToolCallPart) -> records.MarkedText | None:
    # The start of the one argument that says what the call asked for. The
    # model wrote it, so it is marked as the model's words.
    argument = _ASKED_FOR.get(_by_its_app(call.name))
    if argument is None:
        return None
    text = (call.arguments or {}).get(argument)
    if not isinstance(text, str) or not text:
        return None
    return replace(
        marked(text[:_ASKED_FOR_CHARS], "model"), cut=len(text) > _ASKED_FOR_CHARS
    )


def _helper(sub_run: JsonValue) -> str | None:
    child = sub_run.get("child") if isinstance(sub_run, dict) else None
    return child if isinstance(child, str) else None


def _whole(value: JsonValue) -> bool:
    # A whole number, and not a bool, which Python counts as one.
    return isinstance(value, int) and not isinstance(value, bool)
