"""The fold's cases for a question: how it is asked and how it ends.

The harness writes every word of a question from the saved call: the
reply that made the call, and the question's own event.
"""

from dataclasses import replace

from lamplighter.core.button_answers import CANNOT_UNDO
from lamplighter.core.link.marked_text import marked
from lamplighter.core.link.project_session import place_of_channel
from lamplighter.core.link.session_fold import Folded, SessionFold
from lamplighter.ports import Event, ToolCallPart, canonical_json
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject, JsonValue

# The reasons a question needs its code, as the code saves them. Each is a
# reason for the stronger confirmation.
_CODE_REASONS: tuple[records.StrongReason, ...] = (
    "cannot_undo",
    "outside_text",
    "standing_change",
)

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
    call = _call_of(fold, payload)
    question = None if call is None else _question(session, run, call, payload, event)
    if question is None:
        return None
    session = replace(session, question=question.id)
    run = replace(run, state="asking")
    asked = replace(fold, session=session, run=run, question=question)
    changes = (
        records.ItemChange(session=session.id, item=question),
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
    if not _is_open(fold, payload):
        return Folded(fold, (), True)
    ending: records.QuestionEnding = "unexpected" if unexpected else answer
    on = place_of_channel(channel) if channel is not None else None
    kind, key = _proof_of(proof) if answer == "yes" else (None, None)
    return end_question(
        fold, ending, event.at, on=on, answered_with=kind, answered_key=key
    )


def approval_expired(fold: SessionFold, event: Event) -> Folded | None:
    """End the open question as unanswered in its time."""
    if not _is_open(fold, event.payload):
        return Folded(fold, (), True)
    return end_question(fold, "expired", event.at)


def approval_superseded(fold: SessionFold, event: Event) -> Folded | None:
    """End the open question as set aside, as a plain message sets it aside."""
    if not _is_open(fold, event.payload):
        return Folded(fold, (), True)
    return end_question(fold, "set_aside", event.at)


def end_question(
    fold: SessionFold,
    ending: records.QuestionEnding,
    at: records.Time,
    *,
    on: records.Place | None = None,
    answered_with: records.ProofKind | None = None,
    answered_key: str | None = None,
) -> Folded:
    """End the open question, clear any answer waiting, and free the session.

    A run that was asking goes back to work. A run that has ended stays
    ended. `on` is where the answer came from, None for an ending with no
    answer. The place of an answer saved before answers named one is the
    place the session began on, since no session moved before then.
    """
    question, session = fold.question, fold.session
    if question is None or session is None:
        raise ValueError("only an open question of a session can end")
    if on is None and ending in ("yes", "no", "unexpected"):
        on = session.began_on
    question = replace(
        question,
        ending=ending,
        ended_at=at,
        ended_on=on,
        answered_with=answered_with,
        answered_key=answered_key,
        answer_waiting=None,
    )
    session = replace(session, question=None)
    changes: list[records.Change] = [
        records.ItemChange(session=session.id, item=question)
    ]
    run = fold.run
    if run is not None and run.state == "asking":
        run = replace(run, state="working")
        changes.append(records.RunChange(run=run))
    changes.append(records.SessionChange(session=session))
    ended = replace(fold, session=session, run=run, question=None)
    return Folded(ended, tuple(changes), True)


def _is_open(fold: SessionFold, payload: JsonObject) -> bool:
    # An ending of a question that is not the open one, such as an answer
    # to a question a run's end closed, changes nothing.
    question = fold.question
    return question is not None and payload.get("approval_id") == question.id


def _call_of(fold: SessionFold, payload: JsonObject) -> ToolCallPart | None:
    reply, seq, place = fold.reply, payload.get("reply_seq"), payload.get("call_index")
    if reply is None or reply.seq != seq or not isinstance(place, int):
        return None
    return reply.calls[place] if 0 <= place < len(reply.calls) else None


def _question(
    session: records.Session,
    run: records.Run,
    call: ToolCallPart,
    payload: JsonObject,
    event: Event,
) -> records.Question | None:
    texts = [
        payload.get(key)
        for key in (
            "approval_id",
            "action_hash",
            "summary",
            "expires_at",
            "rule_id",
            "reason",
        )
    ]
    reason, outward = payload.get("code_reason"), payload.get("outward")
    saved_class = payload.get("action_class")
    action_class = _UNKNOWN_CLASS if saved_class is None else saved_class
    if not all(isinstance(text, str) for text in texts):
        return None
    if reason is not None and reason not in _CODE_REASONS:
        return None
    if action_class not in records.ACTION_CLASS_VALUES:
        return None
    if outward is not None and not isinstance(outward, bool):
        return None
    approval_id, shown, summary, expires_at, rule, rule_reason = (
        str(text) for text in texts
    )
    return records.Question(
        id=approval_id,
        session=session.id,
        run=run.id,
        step=f"{session.id}/{payload.get('reply_seq')}/{payload.get('call_index')}",
        at=event.at,
        expires_at=expires_at,
        level="press" if reason is None else "strong",
        why_strong=reason,
        accepts=(),
        summary=marked(summary, "harness"),
        tool=call.name,
        action_class=action_class,
        arguments=_arguments(call),
        can_undo=action_class not in CANNOT_UNDO,
        outward=True if outward is None else outward,
        rule=rule,
        rule_reason=marked(rule_reason, "harness"),
        shown=shown,
        asked_on=session.reply_place,
        job=session.job,
        parent=session.parent,
    )


def _arguments(call: ToolCallPart) -> tuple[records.Argument, ...]:
    # Every argument, in the model's order, as text the model wrote.
    return tuple(
        records.Argument(name=name, value=marked(_as_text(value), "model"))
        for name, value in (call.arguments or {}).items()
    )


def _as_text(value: JsonValue) -> str:
    return value if isinstance(value, str) else canonical_json(value)


def _proof_of(proof: JsonValue) -> tuple[records.ProofKind | None, str | None]:
    # The kind of proof a yes came with, and the key that signed it.
    if not isinstance(proof, dict):
        return None, None
    kind, key = proof.get("kind"), proof.get("key")
    if kind not in records.PROOF_KIND_VALUES:
        return None, None
    return kind, key if isinstance(key, str) else None
