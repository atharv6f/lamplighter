"""Ends a run in two moves: save the end batch, then deliver it and close the run."""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core import harness_texts
from lamplighter.core.asking import ASKED
from lamplighter.core.attempts_report import attempts_report
from lamplighter.core.check_step import not_run_verdict, verdict_payload
from lamplighter.core.claimed_change import reply_differs
from lamplighter.core.copy_footer import copy_line
from lamplighter.core.effect_step import close_unstarted
from lamplighter.core.event_types import (
    APPROVAL_SUPERSEDED,
    CANCELLED,
    CHECK_VERDICT,
    LIMIT_HIT,
    REPLY_READY,
    TOOL_RESULT,
)
from lamplighter.core.follow_up import ask_after_the_reply
from lamplighter.core.footer_undo import undo_lines
from lamplighter.core.job_ending import (
    JobEnding,
    saved_ending,
    words_that_end,
)
from lamplighter.core.job_question import question_text
from lamplighter.core.job_run_before import job_facts
from lamplighter.core.job_stand import RunToStand, ended_well, write_standing
from lamplighter.core.look_ending import how_it_went, look_ending
from lamplighter.core.next_move import EndRun
from lamplighter.core.reply_footer import footer_of, with_footer
from lamplighter.core.routing import finish_routing
from lamplighter.core.run_changes import changes_of_chain
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_events import in_run, open_run_id
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import Ending, RunReason, RunView
from lamplighter.core.second_look import JobFacts, second_look
from lamplighter.core.telling import stays_on_the_mac
from lamplighter.core.tool_step import harness_result
from lamplighter.ports import (
    RUN_END,
    Failure,
    InboxEntry,
    JsonObject,
    JsonValue,
    NewEvent,
    OccurrenceRow,
    Outbound,
    TestRules,
    event_id_for,
    job_from_json,
    out_id_for,
    to_plain,
    utc_text,
)
from lamplighter.ports.owner_records import Place


@dataclass(frozen=True, slots=True)
class TurnEnd:
    """The run that one call of the loop ended, the seq of its `run_end`, and why."""

    run_id: str
    last_seq: int
    reason: RunReason


async def end_run(
    session_id: str,
    view: RunView,
    move: EndRun,
    rules: TestRules | None,
    deps: Deps,
) -> Failure | None:
    """Save the end batch: why the run ended, a `not_run` result for each open
    call, the verdict when the run has none, and `reply_ready` with what you
    are told, the footer under it.

    A run that ends `done` was checked first, so its verdict is saved, but
    for one that ends with a question to you. That one, and any other ending
    of a run with no verdict, gets `unknown`, saying the check did not run, so
    every run carries exactly one verdict. `rules` are the test rules the run
    has now, which the footer's tests result must match.

    A question still open is closed in the batch, as set aside by the run's
    end. One you answered is closed already and gets nothing more, so no
    question is closed twice. What a job's own run asks you is saved with its
    reply, and stays open after it.

    First the ledger row of each open call that was begun and never started
    is closed as failed, with the call's `not_run` payload. Nothing is sent
    and the run stays open, so a kill after this batch is carried on by
    closing the run.
    """
    at = utc_text(deps.clock.now())
    batch: list[NewEvent] = []
    if move.limit is not None:
        payload = {
            "limit": move.limit.limit,
            "used": move.limit.used,
            "allowed": move.limit.allowed,
        }
        batch.append(in_run(view, at, LIMIT_HIT, payload))
    if move.reason == "cancelled":
        batch.append(in_run(view, at, CANCELLED, {}))
    asked = (call.request for call in view.open_calls if call.request is not None)
    # Calls that share a question close it once.
    still_open = {each.approval_id: each for each in asked if not each.closed}
    for request in still_open.values():
        closing = {"approval_id": request.approval_id, "by": "run_end"}
        cause = event_id_for(session_id, request.seq)
        batch.append(in_run(view, at, APPROVAL_SUPERSEDED, closing, cause=cause))
    answered = [
        (call, harness_result(call, "not_run", harness_texts.not_run(call.call.name)))
        for call in view.open_calls
    ]
    closed = await close_unstarted(session_id, answered, deps)
    if isinstance(closed, Failure):
        return closed
    for call, result in answered:
        batch.append(in_run(view, at, TOOL_RESULT, result, cause=call.reply_id))
    if view.verdict is None:
        if move.reason == "done" and move.detail != ASKED:
            raise ValueError("a run ends done only after its check")
        verdict = not_run_verdict(view.check, move.reason, move.detail)
        payload = verdict_payload(verdict, view.attempt, None)
        batch.append(in_run(view, at, CHECK_VERDICT, payload))
    # Read after the unstarted rows are closed, so the footer sees them as
    # they now stand.
    footed = await _footed(session_id, view, move, rules, deps)
    if isinstance(footed, Failure):
        return footed
    ready: dict[str, JsonValue] = {
        "text": footed.text,
        # Kept apart too, so nothing has to tell the harness's lines from
        # the model's by how they look.
        "footer": footed.footer,
        "differs": footed.differs,
        "kind": move.kind,
        "run_reason": move.reason,
        "run_detail": move.detail,
        "held": move.held,
        "repair": move.repair,
        # A reply a repair follows keeps its own text apart from the
        # footer and any report, for that repair to be told it and, when
        # held, for the report of a later repair to bring back.
        "own_text": move.text if move.repair else None,
    }
    ready.update(_of_a_job(move))
    batch.append(in_run(view, at, REPLY_READY, ready))
    saved = await deps.log.append(session_id, batch, view.last_seq)
    return saved if isinstance(saved, Failure) else None


def _of_a_job(move: EndRun) -> dict[str, JsonValue]:
    # What only the end of a job's run, or of its follow-up, holds.
    kept: dict[str, JsonValue] = {}
    if move.question is not None:
        # The text holds it too, for a phone or a terminal.
        kept["question"] = to_plain(move.question)
    if move.asked_about:
        kept["asked_about"] = to_plain(move.asked_about)
    if move.asked_instead:
        kept["asked_instead"] = list[JsonValue](move.asked_instead)
    return kept


@dataclass(frozen=True, slots=True)
class _Footed:
    # The reply as it is sent, the footer under it, and whether the reply
    # claims a change the record does not hold.
    text: str
    footer: str | None
    differs: bool


async def _footed(
    session_id: str,
    view: RunView,
    move: EndRun,
    rules: TestRules | None,
    deps: Deps,
) -> _Footed | Failure:
    # A repair's reply reports the attempts before it, whatever its end,
    # and its footer covers what every attempt of the chain changed.
    effects = await deps.ledger.effects_of(session_id)
    if isinstance(effects, Failure):
        return effects
    undo = await undo_lines(session_id, view, effects, deps.undoer)
    text = move.text
    if view.earlier:
        report = attempts_report(view.earlier, effects, move.reason == "done")
        text = f"{text}\n\n{report}"
    if move.question is not None:
        text = f"{text}\n\n{question_text(move.question)}"
    # A run in a copy ends with a save, so its newest save is the copy as
    # the run leaves it.
    under = list(undo)
    if move.reason == "cancelled" and move.kind == "reply":
        under.insert(0, harness_texts.STOPPED_LINE)
    if view.saved_copy is not None:
        under.append(copy_line(view.saved_copy, view.tests, rules))
    differs = move.reason == "done" and reply_differs(move.text, view, effects)
    footer = footer_of(view.verdict, differs, changes_of_chain(view, effects), under)
    return _Footed(with_footer(text, footer), footer, differs)


async def close_run(
    session_id: str,
    view: RunView,
    ending: Ending,
    stops: Sequence[InboxEntry],
    spec: RunSpec,
    deps: Deps,
) -> TurnEnd | Failure:
    """Use up the pending stops, enqueue the reply, then save `run_end`.

    The enqueue comes before `run_end`, so a kill between them leaves an
    open run that the next pass closes, and never a closed run whose reply
    is in no outbox. Each write is a no-op when it is made a second time.
    A sub-run's child enqueues nothing: its reply is its parent's report.
    A rehearsal's reply goes to no outbox: it is in its log, as every
    reply is, and nobody is sent it. Nor does a look's, or a comment's, which is
    put under the comment. The end of a handed call is shown where you pressed. A
    held reply is not enqueued either: it stays in the log, and the repair that
    follows it answers instead.
    `run_end` holds why a run that passed is worth a second look, and how a
    job's own run said the job went, or None when it never said. Before it,
    where the job stands is written, when that run ended well, and the row that
    puts to you what it put aside.
    """
    run_id = open_run_id(view)
    asked = await ask_after_the_reply(session_id, view, ending, deps)
    if asked is not None:
        return asked
    routes = [(stop.inbox_id, ending.seq) for stop in stops]
    marked = await finish_routing(session_id, routes, deps)
    if marked is not None:
        return marked
    looked = await _second_look(session_id, view, spec, deps)
    if isinstance(looked, Failure):
        return looked
    row = await _job_row(session_id, spec, deps)
    if isinstance(row, Failure):
        return row
    said = how_it_went(view.calls, spec, _until_words(row)) if spec.for_job else None
    if _is_sent(view, spec) and not ending.held:
        # A quiet reply names the Mac as its place, which comes before its
        # session's, so the sender leaves it for the app.
        quiet = stays_on_the_mac(view, looked.job, looked.looks, said)
        place: Place | None = "mac" if quiet else None
        queued = await _enqueue_ending(session_id, view, ending, place, deps)
        if queued is not None:
            return queued
    if row is not None and said is not None:
        failed = await _stand(row, view, ending, said, deps)
        if failed is not None:
            return failed
    payload: JsonObject = {
        "reason": ending.run_reason,
        "detail": ending.run_detail,
        "second_look": list[JsonValue](looked.looks),
        "job_ending": None if said is None else saved_ending(said),
        **_what_it_found(view, spec),
    }
    end = in_run(view, utc_text(deps.clock.now()), RUN_END, payload)
    seq = await deps.log.append(session_id, (end,), view.last_seq)
    if isinstance(seq, Failure):
        return seq
    return TurnEnd(run_id=run_id, last_seq=seq, reason=ending.run_reason)


@dataclass(frozen=True, slots=True)
class _Looked:
    # The reasons a run is worth a second look, and its job's facts, which
    # are read only for a pass.
    looks: list[JsonObject]
    job: JobFacts | None


async def _second_look(
    session_id: str, view: RunView, spec: RunSpec, deps: Deps
) -> _Looked | Failure:
    # Worked out once, as the run ends, and saved with it: a later change
    # to the reasons never rewrites an old run. Only a pass has any, so
    # only a pass reads the log and the ledger again.
    if view.verdict is None or view.verdict.outcome != "pass":
        return _Looked(looks=[], job=None)
    events = await deps.log.read(session_id, 0)
    if isinstance(events, Failure):
        return events
    job = None
    if deps.jobs is not None:
        job = await job_facts(session_id, view.trigger, deps.log, deps.jobs)
        if isinstance(job, Failure):
            return job
    return _Looked(looks=second_look(events, view, spec, job), job=job)


# The runs whose reply goes to no outbox: each is read somewhere else.
_NOT_SENT = ("shadow", "comment", "handed")


def _is_sent(view: RunView, spec: RunSpec) -> bool:
    # A child's reply is its parent's report, so it goes to no outbox. A look's is
    # read by nobody: what it found is told by its findings.
    child = view.parent_session is not None
    return not child and spec.kind not in _NOT_SENT and spec.look is None


def _what_it_found(view: RunView, spec: RunSpec) -> JsonObject:
    # Only a look's end holds what it found, which the tick keeps from here.
    found = None if spec.look is None else look_ending(view.calls)
    return {} if found is None else {"look_ending": to_plain(found)}


async def _job_row(
    session_id: str, spec: RunSpec, deps: Deps
) -> OccurrenceRow | None | Failure:
    # A rehearsal's session has no row: it is no run of the job.
    if not spec.for_job or deps.jobs is None:
        return None
    return await deps.jobs.of_session(session_id)


def _until_words(row: OccurrenceRow | None) -> str | None:
    return None if row is None else words_that_end(job_from_json(row.job_json))


async def _stand(
    row: OccurrenceRow, view: RunView, ending: Ending, said: JobEnding, deps: Deps
) -> Failure | None:
    if deps.saved_jobs is None or not ended_well(view, ending.run_reason, said):
        return None
    events = await deps.log.read(row.session_id or "", 0)
    if isinstance(events, Failure):
        return events
    run = RunToStand(row, events, view.kept_here, said)
    return await write_standing(run, deps.saved_jobs, deps.log)


async def _enqueue_ending(
    session_id: str, view: RunView, ending: Ending, place: Place | None, deps: Deps
) -> Failure | None:
    out = Outbound(
        out_id=out_id_for(session_id, ending.seq),
        session_id=session_id,
        kind=ending.kind,
        text=ending.text,
        # Only the model's own reply says when its message was seen.
        stamp=view.stamp if ending.kind == "reply" else None,
        place=place,
    )
    queued = await deps.outbox.enqueue(out)
    return queued if isinstance(queued, Failure) else None
