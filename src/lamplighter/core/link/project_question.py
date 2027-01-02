"""The fold's cases for a question: how it is asked and how it ends.

The harness writes every word of a question from the saved call: the
reply that made the call, and the question's own event.
"""

from dataclasses import replace

from lamplighter.core.account_picks import SavedPick
from lamplighter.core.attached_sheet import as_asked
from lamplighter.core.changed_call import MayChange, form_of, read_may_change
from lamplighter.core.disk_folders import folder_asked
from lamplighter.core.kind_of_yes import CANNOT_UNDO
from lamplighter.core.link.marked_text import marked
from lamplighter.core.link.own_pages import own_change_asked
from lamplighter.core.link.project_session import place_of_channel
from lamplighter.core.link.project_step import step_label, step_target, steps_asked
from lamplighter.core.link.proposed_job import proposed_job
from lamplighter.core.link.question_end import end_question
from lamplighter.core.link.session_fold import Folded, SessionFold
from lamplighter.core.pick_account import PickRule
from lamplighter.ports import Event, ToolCallPart, saved_json
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject, JsonValue

# The reasons a question needs its code, as the code saves them. Each is a
# reason for the stronger confirmation.
_CODE_REASONS: tuple[records.StrongReason, ...] = (
    "cannot_undo",
    "outside_text",
    "standing_change",
    "others_see",
)

# What is said of why a call has its account. A job's own tools were given to it
# by name, and a change is never made in every account.
_WHY: dict[PickRule, records.AccountWhy] = {
    "named": "named",
    "there": "there",
    "chat": "chat",
    "people": "people",
    "main": "main",
}

# The fields of a question saved as text, in the order they are read.
_TEXT_KEYS = (
    "approval_id",
    "action_hash",
    "summary",
    "expires_at",
    "rule_id",
    "reason",
)

# What closed a question that no answer ended: the owner's message set it
# aside, or its run ended first.
_CLOSED_BY: dict[JsonValue, records.QuestionEnding] = {
    "message": "set_aside",
    "run_end": "run_ended",
}

# A question saved before it kept its kind of change is shown as the most
# careful one: a change that cannot be undone and leaves the Mac. Such a
# question ended long ago, since a question closes within its time.
_UNKNOWN_CLASS: records.ActionClass = "irreversible"


def approval_asked(fold: SessionFold, event: Event) -> Folded | None:
    """Make the question, and make it the session's and its run's.

    It names its call by the reply's seq and the call's place in it.
    """
    session, run = fold.session, fold.run
    if session is None or run is None or run.state == "ended":
        return None
    if event.run_id != run.id:
        return None
    payload = event.payload
    found = _call_of(fold, payload)
    question = None if found is None else _question(session, run, found, payload, event)
    also = _also(fold, payload)
    if question is None or found is None or also is None:
        return None
    changeable = _may_change(fold, payload)
    question = replace(
        question,
        account=_account_of(fold, found[2]),
        also=also or None,
        may_change=tuple(
            _shown_changeable(f"{fold.session_id}/{seq}/{place}", *each)
            for (seq, place), each in changeable.items()
        )
        or None,
    )
    session = replace(session, question=question.id)
    run = replace(run, state="asking")
    fold = replace(
        fold, session=session, run=run, question=question, may_change=changeable
    )
    asked, steps = steps_asked(fold, question, _rules(payload))
    changes = (
        records.ItemChange(session=session.id, item=question),
        *(records.ItemChange(session=session.id, item=step) for step in steps),
        records.RunChange(run=run),
        records.SessionChange(session=session),
    )
    return Folded(asked, changes, True)


def approval_answered(fold: SessionFold, event: Event) -> Folded | None:
    """End the open question with its answer, where it came from and its proof."""
    payload = event.payload
    answer, channel = payload.get("answer"), payload.get("channel")
    unexpected, proof = payload.get("unexpected"), payload.get("proof")
    if answer not in ("yes", "no") or not isinstance(unexpected, bool):
        return None
    if channel is not None and not isinstance(channel, str):
        return None
    question = fold.question
    if question is None or not _is_open(fold, payload) or fold.session is None:
        return Folded(fold, (), True)
    ending: records.QuestionEnding = "unexpected" if unexpected else answer
    on = _answered_on(fold.session, channel, payload.get("answered_by"))
    kind, key = _proof_of(proof) if answer == "yes" else (None, None)
    if payload.get("changes"):
        fold = replace(fold, question=replace(question, changed=True))
    return end_question(
        fold, ending, event.at, on=on, answered_with=kind, answered_key=key
    )


def approval_expired(fold: SessionFold, event: Event) -> Folded | None:
    """End the open question as unanswered in its time."""
    if not _is_open(fold, event.payload):
        return Folded(fold, (), True)
    return end_question(fold, "expired", event.at)


def approval_superseded(fold: SessionFold, event: Event) -> Folded | None:
    """End the open question as set aside by a message, or as ended with its run.

    The worker closes a run's open question this way just before the run's
    end. A closing saved before closings named their cause was a message's.
    """
    by = event.payload.get("by", "message")
    if by not in _CLOSED_BY:
        return None
    if not _is_open(fold, event.payload):
        return Folded(fold, (), True)
    return end_question(fold, _CLOSED_BY[by], event.at)


def _is_open(fold: SessionFold, payload: JsonObject) -> bool:
    # An ending of a question that is not the open one, such as an answer
    # to a question a run's end closed, changes nothing.
    question = fold.question
    return question is not None and payload.get("approval_id") == question.id


def _answered_on(
    session: records.Session, channel: str | None, answered_by: JsonValue
) -> records.Place | None:
    # Where the owner's answer came from. An answer saved before answers
    # named their channel came where the session began, since no session
    # moved before then. An answer the harness gave itself, as a bench's or
    # a rehearsal's, came from nowhere.
    if channel is not None:
        return place_of_channel(channel)
    return session.began_on if answered_by == "you" else None


def _also(
    fold: SessionFold, payload: JsonObject
) -> tuple[records.AlsoAsked, ...] | None:
    # The changes that share the question, or None when one does not read.
    saved = payload.get("also", [])
    if not isinstance(saved, list):
        return None
    also: list[records.AlsoAsked] = []
    for own in saved:
        if not isinstance(own, dict):
            return None
        found, kind = _call_of(fold, {**payload, **own}), _kind_of({**payload, **own})
        if found is None or kind is None:
            return None
        seq, place, call = found
        action_class, outward, _ = kind
        also.append(
            records.AlsoAsked(
                step=f"{fold.session_id}/{seq}/{place}",
                tool=call.name,
                label=step_label(call.name),
                target=step_target(call.name, own.get("target")),
                account=_account_of(fold, call),
                action_class=action_class,
                arguments=_arguments(call),
                can_undo=action_class not in CANNOT_UNDO,
                outward=outward,
                seen_by_others=_said(own, "seen_by_others"),
                goes_to=_goes_to(own.get("goes_to")),
            )
        )
    return tuple(also)


def _may_change(
    fold: SessionFold, payload: JsonObject
) -> dict[tuple[int, int], tuple[ToolCallPart, MayChange]]:
    # The calls of the question you may change, in their order.
    also = payload.get("also")
    each = (payload, *(also if isinstance(also, list) else ()))
    calls: dict[tuple[int, int], tuple[ToolCallPart, MayChange]] = {}
    for own in each:
        if not isinstance(own, dict):
            continue
        may = read_may_change(own.get("may_change"))
        found = _call_of(fold, {**payload, **own})
        if may is not None and found is not None:
            seq, place, call = found
            calls[seq, place] = (call, may)
    return calls


def _shown_changeable(
    step: str, call: ToolCallPart, may: MayChange
) -> records.ChangeableCall:
    arguments: list[records.ChangeableArgument] = []
    for name, value in (call.arguments or {}).items():
        form = form_of(value)
        if form is not None:
            arguments.append(records.ChangeableArgument(name=name, form=form))
    return records.ChangeableCall(
        step=step,
        arguments=tuple(arguments),
        accounts=tuple(
            records.AskedAccount(
                id=each.id, app=each.app, name=each.name, address=each.address
            )
            for each in may.accounts
        ),
    )


def _rules(payload: JsonObject) -> tuple[tuple[str, str], ...]:
    # The rule that asked about each change, with its reason, in their order.
    also = payload.get("also")
    each = (payload, *(also if isinstance(also, list) else ()))
    return tuple(
        (str(own.get("rule_id")), str(own.get("reason")))
        for own in each
        if isinstance(own, dict)
    )


def _call_of(
    fold: SessionFold, payload: JsonObject
) -> tuple[int, int, ToolCallPart] | None:
    # The call a question names: by the reply's seq and its place in the
    # reply, never by its id alone, which a later reply may use again. The
    # id must still be the call's.
    reply, place = fold.reply, payload.get("call_index")
    if reply is None or not _whole(payload.get("reply_seq")):
        return None
    if payload.get("reply_seq") != reply.seq or not isinstance(place, int):
        return None
    if not _whole(place) or not 0 <= place < len(reply.calls):
        return None
    call = as_asked(reply.calls[place], payload)
    return (reply.seq, place, call) if payload.get("call_id") == call.id else None


def _question(
    session: records.Session,
    run: records.Run,
    found: tuple[int, int, ToolCallPart],
    payload: JsonObject,
    event: Event,
) -> records.Question | None:
    texts, kind = _saved_texts(payload), _kind_of(payload)
    if texts is None or kind is None:
        return None
    approval_id, action_hash, summary, expires_at, rule, rule_reason = texts
    action_class, outward, reason = kind
    seq, place, call = found
    # A question for several changes is said yes to by the hash of them all.
    card_hash = payload.get("card_hash")
    shown = card_hash if isinstance(card_hash, str) else action_hash
    # What the code gives it. Your setting is applied as the record is sent.
    level: records.ConfirmLevel = "strong" if _sensitive(payload) else "press"
    return records.Question(
        id=approval_id,
        session=session.id,
        run=run.id,
        step=f"{session.id}/{seq}/{place}",
        at=event.at,
        expires_at=expires_at,
        level=level,
        why_strong=reason,
        only_on_mac=payload.get("only_on_mac") is True,
        always=_command(payload.get("always")),
        opens=_opened(payload.get("whole")),
        own_change=own_change_asked(payload.get("whole")),
        accepts=(),
        summary=marked(summary, "harness"),
        tool=call.name,
        label=step_label(call.name),
        # Saved with the question since it was first shown by its parts: a
        # question saved before has none, and its client shows its summary.
        target=step_target(call.name, payload.get("target")),
        action_class=action_class,
        deletes=_said(payload, "deletes"),
        arguments=_arguments(call),
        can_undo=action_class not in CANNOT_UNDO,
        outward=outward,
        seen_by_others=_said(payload, "seen_by_others"),
        goes_to=_goes_to(payload.get("goes_to")),
        rule=rule,
        rule_reason=marked(rule_reason, "harness"),
        shown=shown,
        asked_on=session.reply_place,
        job=session.job,
        parent=session.parent,
        proposes_job=proposed_job(
            payload.get("whole"), (approval_id, shown, level), session.id, event.at
        ),
    )


def _opened(whole: JsonValue) -> records.DiskFolderAsked | None:
    found = folder_asked(whole)
    if found is None:
        return None
    path, access = found
    return records.DiskFolderAsked(path=path, access=access)


def _command(saved: JsonValue) -> tuple[str, ...] | None:
    return tuple(str(word) for word in saved) if isinstance(saved, list) else None


def _account_of(fold: SessionFold, call: ToolCallPart) -> records.AskedAccount | None:
    # The account the call goes to, as its pick was saved with the reply.
    return None if fold.reply is None else _account(fold.reply.picks.get(call.id))


def _account(pick: SavedPick | None) -> records.AskedAccount | None:
    if pick is None or pick.account is None:
        return None
    return records.AskedAccount(
        id=pick.account,
        app=pick.app,
        name=pick.name,
        address=pick.address,
        why=_WHY.get(pick.rule) if pick.several else None,
    )


def _saved_texts(payload: JsonObject) -> tuple[str, ...] | None:
    # The question's id, its action's hash, its summary, its expiry, its
    # rule and the rule's reason, each saved as text.
    texts = tuple(payload.get(key) for key in _TEXT_KEYS)
    return (
        tuple(str(text) for text in texts)
        if all(isinstance(text, str) for text in texts)
        else None
    )


def _kind_of(
    payload: JsonObject,
) -> tuple[records.ActionClass, bool, records.StrongReason | None] | None:
    # The kind of change, whether it leaves the Mac, and why only its code
    # may say yes. A question saved before it kept its kind is shown as
    # the most careful.
    saved_class, outward = payload.get("action_class"), payload.get("outward")
    reason = payload.get("code_reason")
    action_class = _UNKNOWN_CLASS if saved_class is None else saved_class
    if action_class not in records.ACTION_CLASS_VALUES:
        return None
    if reason is not None and reason not in _CODE_REASONS:
        return None
    if outward is not None and not isinstance(outward, bool):
        return None
    return action_class, True if outward is None else outward, reason


def _said(payload: JsonObject, fact: str) -> bool | None:
    # None for a question saved before it said so. The card then says nothing of it.
    said = payload.get(fact)
    return said if isinstance(said, bool) else None


def _sensitive(payload: JsonObject) -> bool:
    saved = payload.get("sensitive")
    if isinstance(saved, bool):
        return saved
    return payload.get("code_reason") is not None


def _goes_to(saved: JsonValue) -> records.GoesTo | None:
    if not isinstance(saved, dict):
        return None
    place, name = saved.get("id"), saved.get("name")
    if not isinstance(place, str):
        return None
    # Whoever named the channel chose these words.
    named = marked(name, "outside") if isinstance(name, str) else None
    return records.GoesTo(id=place, name=named)


def _arguments(call: ToolCallPart) -> tuple[records.Argument, ...]:
    # Every argument, in the model's order, as text the model wrote.
    return tuple(
        records.Argument(name=name, value=marked(_as_text(value), "model"))
        for name, value in (call.arguments or {}).items()
    )


def _as_text(value: JsonValue) -> str:
    # A value that is not text is written as the reply saved it, which
    # allows floats, as a model's arguments may hold them.
    return value if isinstance(value, str) else saved_json(value)


def _whole(value: JsonValue) -> bool:
    # A whole number, and not a bool, which Python counts as one.
    return isinstance(value, int) and not isinstance(value, bool)


def _proof_of(proof: JsonValue) -> tuple[records.ProofKind | None, str | None]:
    # The kind of proof a yes came with, and the key that signed it.
    if not isinstance(proof, dict):
        return None, None
    kind, key = proof.get("kind"), proof.get("key")
    if kind not in records.PROOF_KIND_VALUES:
        return None, None
    return kind, key if isinstance(key, str) else None


def answer_saved(fold: SessionFold, event: Event) -> Folded | None:
    """Mark the open question's answer as saved, waiting for a worker to take it.

    It changes nothing when the question it names is not the open one: the
    question closed before the worker reached the press.
    """
    payload = event.payload
    answer, press = payload.get("answer"), payload.get("press")
    if answer not in records.ANSWER_VALUES or not isinstance(press, str):
        return None
    if payload.get("session") != fold.session_id:
        return None
    question = fold.question
    if question is None or not _is_open(fold, payload):
        return Folded(fold, (), True)
    question = replace(
        question, answer_waiting=records.WaitingAnswer(answer=answer, at=event.at)
    )
    waits = replace(fold, question=question, waiting_press=press)
    return Folded(
        waits, (records.ItemChange(session=fold.session_id, item=question),), True
    )


def answer_not_taken(fold: SessionFold, event: Event) -> Folded | None:
    """Clear the saved answer the worker used up without taking it.

    The worker gives the event the press's own id. The question stays open
    for another answer. A message used up this way that was no saved
    answer changes nothing here.
    """
    question = fold.question
    if question is None or event.event_id != fold.waiting_press:
        return Folded(fold, (), True)
    question = replace(question, answer_waiting=None)
    cleared = replace(fold, question=question, waiting_press=None)
    return Folded(
        cleared, (records.ItemChange(session=fold.session_id, item=question),), True
    )
