"""Whether a job may send this by itself, as you agreed with one touch at set-up.

A job's line names one tool, one place in one account and how often. Code holds a
call to each of them, and to how the job's run went. Where anything doesn't fit,
nothing is refused here: the call goes the way of any other, and you are asked.
"""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import cast

from lamplighter.core.accounts import is_connector_name, server_of
from lamplighter.core.answered_calls import answered_calls
from lamplighter.core.event_types import (
    CHECK_VERDICT,
    RUN_END,
    RUN_STARTED,
    USER_MESSAGE,
)
from lamplighter.core.harness_texts import FAIL_BEFORE_YOUR_YES
from lamplighter.core.held_texts import SendRead, reads_of_sends
from lamplighter.core.job_run_before import JOB_TRIGGERS
from lamplighter.core.job_runs import job_of
from lamplighter.core.job_state import job_state
from lamplighter.core.late_yes import LATE_AFTER
from lamplighter.core.policy import HELD_SEND, Decision
from lamplighter.core.put_aside import FOLLOW_UP
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import OpenCall, RunView
from lamplighter.core.send_call import place_in, text_in
from lamplighter.core.send_checks import ReadText, ToSend
from lamplighter.core.shared_words import shown_words
from lamplighter.core.user_message import before_of
from lamplighter.ports import (
    Effect,
    Event,
    Failure,
    JsonObject,
    ScheduledJob,
    SendLine,
    SendRule,
    ToolEntry,
    job_with_id,
    told_text,
)

# The state of a change that surely was not made. Any other counts as sent, so a
# kill in the middle never sends twice.
_NOT_SENT = "failed"
# The answers that say you did not let a change be made.
_NOT_LET = ("declined", "expired")


@dataclass(frozen=True, slots=True)
class Sending:
    """A call that one of the job's lines covers, and what is known of its text.

    `read` is None until the text was read. `words_looked_at` says that an earlier
    text to this place was held in the open run, so the model was told once of words
    that weren't read, and is not told again. `held_before` says that one was held for
    more than new words: only that uses up the one time it may write the text again.
    """

    line: SendLine
    rule: SendRule
    text: str
    job: ScheduledJob
    read: SendRead | None
    words_looked_at: bool
    held_before: bool

    def answer(self, allowed: Decision) -> Decision:
        """Give what the reading makes of a call that the policy lets go by the line."""
        if self.read is None:
            return Decision("ask", HELD_SEND, "nobody has read it through yet")
        if not self.read.reasons:
            return allowed
        reason = "; ".join(self.read.reasons)
        rewrite = self.read.may_rewrite and not self.held_before
        if rewrite:
            return Decision("deny", HELD_SEND, reason, others_words=self.read.told)
        return Decision("ask", HELD_SEND, reason)


@dataclass(frozen=True, slots=True)
class HeldBefore:
    """A text that no line covers now, and that was held when it was read earlier."""

    reasons: tuple[str, ...]

    def answer(self, found: Decision) -> Decision:
        """Give a question the reasons that the reading found, so that you see them."""
        if found.decision != "ask":
            return found
        return Decision("ask", HELD_SEND, "; ".join(self.reasons))


async def line_of(
    session_id: str, call: OpenCall, entry: ToolEntry, deps: Deps
) -> tuple[SendLine, ScheduledJob] | None | Failure:
    """Give the job's line that this call keeps to, with the job as it is saved now.

    The call must say the place, to the character, and the text, and nothing else.
    None for a job that was paused, ended, removed or changed since.
    """
    rule, given = entry.sends, call.call.arguments
    if rule is None or given is None or set(given) != {rule.to, *rule.texts}:
        return None
    if deps.jobs is None or deps.saved_jobs is None:
        return None
    to = place_in(given[rule.to])
    if to is None or text_in(given, rule.texts) is None:
        return None
    row = await deps.jobs.of_session(session_id)
    if row is None or isinstance(row, Failure):
        return row
    saved = await deps.saved_jobs.all()
    if isinstance(saved, Failure):
        return saved
    job = job_with_id([each.job for each in saved], row.job_id)
    if job is None or job_state(job, deps.clock.now()) != "on":
        return None
    # The run worked by the job as it was then: a line agreed to for other words
    # is no yes to what this one wrote.
    if told_text(job) != told_text(job_of(row)):
        return None
    lines = (e for e in job.sends if e.tool == call.call.name and e.to == to)
    line = next(lines, None)
    return None if line is None else (line, job)


async def sending_of(
    session_id: str,
    view: RunView,
    call: OpenCall,
    entry: ToolEntry,
    events: Sequence[Event],
    messages_waiting: bool,
    deps: Deps,
) -> Sending | None | Failure:
    """Give how a line covers a call of a job's follow-up, or None when none does.

    A send comes last, so only the follow-up makes one: the job's reply is out by
    then, and its check is in.
    """
    if view.trigger != FOLLOW_UP or messages_waiting or entry.sends is None:
        return None
    ended_at = _went_well_at(events)
    if ended_at is None or not _only_the_job_spoke(events):
        return None
    # "Training is today" is wrong tomorrow, after a Mac that slept or a long hold.
    if deps.clock.now() - ended_at >= LATE_AFTER or _you_said_no(events, call, entry):
        return None
    found = await line_of(session_id, call, entry, deps)
    if found is None or isinstance(found, Failure):
        return found
    line, job = found
    sent = await deps.ledger.effects_of(session_id)
    if isinstance(sent, Failure):
        return sent
    place = entry.sends.to
    already = [
        effect
        for effect in sent
        if effect.action.tool == line.tool
        and place_in(effect.action.args.get(place)) == line.to
        and effect.state != _NOT_SENT
        and not _is_of(effect, call)
    ]
    if len(already) >= line.most:
        return None
    arguments = call.call.arguments or {}
    read = None
    looked_at = held = False
    for one in _reads(events, view.run_id):
        if (one.call_id, one.reply_seq) == (call.call.id, call.reply_seq):
            read = one
        elif (one.tool, one.to) == (line.tool, line.to) and one.reasons:
            looked_at = True
            held = held or not one.only_new_words
    text = cast(str, text_in(arguments, entry.sends.texts))
    return Sending(line, entry.sends, text, job, read, looked_at, held)


def held_before(
    call: OpenCall, entry: ToolEntry, events: Sequence[Event]
) -> HeldBefore | None:
    """Give why this very text was held earlier in the session, None if it wasn't."""
    given = call.call.arguments
    if entry.sends is None or given is None:
        return None
    place = place_in(given.get(entry.sends.to))
    text = text_in(given, entry.sends.texts)
    for read in reversed(reads_of_sends(events)):
        if (read.tool, read.to, read.text) == (call.call.name, place, text):
            return HeldBefore(read.reasons) if read.reasons else None
    return None


def _you_said_no(events: Sequence[Event], call: OpenCall, entry: ToolEntry) -> bool:
    # After a no to one text for a place, or none in time, another one asks too.
    if entry.sends is None or call.call.arguments is None:
        return False
    place = entry.sends.to
    to = place_in(call.call.arguments.get(place))
    return any(
        answered.harness in _NOT_LET
        and answered.name == call.call.name
        and place_in(answered.arguments.get(place)) == to
        for answered in answered_calls(events)
    )


def _is_of(effect: Effect, call: OpenCall) -> bool:
    # A kill just before this call was made left its own row, and nothing went out.
    made_by = (effect.action.reply_seq, effect.action.call_index)
    return effect.state == "intended" and made_by == (call.reply_seq, call.place)


def _reads(events: Sequence[Event], run_id: str | None) -> tuple[SendRead, ...]:
    return reads_of_sends(event for event in events if event.run_id == run_id)


def _went_well_at(events: Sequence[Event]) -> datetime | None:
    # When the job's newest attempt ended, if it did all that was asked and its check
    # found no fault. A fail that isn't counted, since a change waited, may still be
    # one.
    starts = [
        event.run_id
        for event in events
        if event.type == RUN_STARTED and event.payload.get("trigger") in JOB_TRIGGERS
    ]
    if not starts:
        return None
    run = [event for event in events if event.run_id == starts[-1]]
    end = next((event for event in run if event.type == RUN_END), None)
    verdict = next((event for event in run if event.type == CHECK_VERDICT), None)
    if end is None or verdict is None or end.payload.get("reason") != "done":
        return None
    said = end.payload.get("job_ending")
    if not isinstance(said, dict) or said.get("ending") == "could_not_finish":
        return None
    if _found_a_fault(verdict.payload):
        return None
    return datetime.fromisoformat(end.at)


def _found_a_fault(verdict: JsonObject) -> bool:
    if verdict.get("outcome") == "fail":
        return True
    evidence = verdict.get("evidence")
    pieces = evidence if isinstance(evidence, list) else []
    return any(
        isinstance(piece, dict) and piece.get("text") == FAIL_BEFORE_YOUR_YES
        for piece in pieces
    )


def _only_the_job_spoke(events: Sequence[Event]) -> bool:
    # With a message of yours, the session read more than the job may, and you are
    # there to be asked.
    return all(
        event.payload.get("job_id") is not None
        or event.payload.get("follow_up") is not None
        for event in events
        if event.type == USER_MESSAGE
    )


def to_send(sending: Sending, events: Sequence[Event], spec: RunSpec) -> ToSend:
    """Give the text with all that the job's runs in this session read before it."""
    server = server_of(sending.line.tool)
    whose = next(
        (each.whose for each in spec.connector_sets if each.server == server), None
    )
    app = server if whose is None else whose.called
    return ToSend(
        text=sending.text,
        # The model was told the day with the brief, and may name it.
        job="\n".join((told_text(sending.job), *_told_times(events))),
        readers=_readers(sending, app),
        read=tuple(_read_in(events)),
        only_from=server if whose is not None and whose.company else None,
    )


def _readers(sending: Sending, app: str) -> str:
    if sending.rule.look_up is None:
        return f"whoever reads the mail of {sending.line.to}, sent with {app}"
    return f"everyone in {sending.line.name} on {app}"


def _told_times(events: Sequence[Event]) -> Iterator[str]:
    for event in events:
        told = event.payload.get("told_time")
        if event.type == USER_MESSAGE and isinstance(told, str):
            yield told


def _read_in(events: Sequence[Event]) -> Iterator[ReadText]:
    for event in events:
        before = before_of(event.payload) if event.type == USER_MESSAGE else None
        if before is not None:
            # What earlier runs wrote no longer says which account it came from.
            yield ReadText(f"{before.told}\n{before.said}")
    for call in answered_calls(events):
        if call.harness is None:
            server = server_of(call.name) if is_connector_name(call.name) else None
            yield ReadText(shown_words({"text": call.text}), server)
