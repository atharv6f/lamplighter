"""The fold's cases for a run: start, use, limit, verdict, end and seen mark."""

from collections.abc import Mapping, Sequence
from dataclasses import replace

from lamplighter.core.account_picks import pick_of
from lamplighter.core.asking import ASKED
from lamplighter.core.copy_footer import tests_said
from lamplighter.core.event_types import TOOL_RESULT
from lamplighter.core.found_run import FOUND
from lamplighter.core.job_ending import JobEnding, is_yours_to_do
from lamplighter.core.job_run_before import JOB_TRIGGERS
from lamplighter.core.link.marked_text import marked
from lamplighter.core.link.project_undo import can_undo
from lamplighter.core.link.question_end import end_question
from lamplighter.core.link.session_fold import (
    Folded,
    NewestReply,
    SessionFold,
    session_mode,
)
from lamplighter.core.next_move import CALLS_REFUSED, REPEATED_CALL
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import final_text, said_beside_calls, tool_calls
from lamplighter.core.run_end_words import why_it_ended
from lamplighter.core.run_summary import run_summary, sub_runs_cost
from lamplighter.ports import CheckVerdict, Event, TestsOnTree, from_stored
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonValue

# The workspace mode of a review's copy, which makes its session a review.
_REVIEW = "review"

# The harness's line for each reason, but a pass after repairs, which
# counts them.
_LINES: dict[records.SecondLookReason | None, str] = {
    "ran_late": "Ran late, as a catch-up.",
    "moved_up": "Moved up to a larger model part way.",
    "near_limit": "Ended close to one of its limits.",
    "step_refused": "A step was refused or not approved, and the run went on.",
    "flagged_text": "Read text the screen flagged, and went on.",
    "first_after_change": (
        "First run since the job, its check or the version in use changed."
    ),
}


# What kept a failed run from an answer, by the detail its end saved. Any
# other failure of a model is saved as `model_<kind>`.
_TROUBLES: dict[str, records.RunTrouble] = {
    "no_model": "no_model",
    "no_key": "no_key",
    "model_out_of_credit": "out_of_credit",
    "model_needs_user": "key_refused",
    "empty_reply": "model_failed",
    "reply_cut": "model_failed",
    REPEATED_CALL: "model_failed",
    CALLS_REFUSED: "model_failed",
    "compaction_failed": "model_failed",
    "context_too_large": "model_failed",
}


def run_started(fold: SessionFold, event: Event) -> Folded | None:
    """Make the run, and make it the session's run.

    A session's first run decides between a chat, a coding session and a
    review, by the copy it works in. A run that is kept on this Mac keeps the
    session here too, until you send it elsewhere.
    """
    payload = event.payload
    session = fold.session
    config, code_revision = payload.get("config_id"), payload.get("code_revision")
    trigger, attempt = payload.get("trigger"), payload.get("attempt")
    check, kept_here = payload.get("check"), payload.get("kept_here")
    name = check.get("name") if isinstance(check, dict) else None
    if session is None or event.run_id is None or not isinstance(name, str):
        return None
    if not isinstance(config, str) or not isinstance(code_revision, str):
        return None
    if trigger not in records.RUN_TRIGGER_VALUES or not _whole(attempt):
        return None
    if not isinstance(kept_here, bool) or not isinstance(attempt, int):
        return None
    run = records.Run(
        id=event.run_id,
        session=session.id,
        trigger=trigger,
        attempt=attempt,
        state="working",
        started_at=event.at,
        check=name,
        differs=False,
        kept_here=kept_here,
        mode=session_mode(fold),
        answers="normal",
        config=config,
        code_revision=code_revision,
        changes=0,
        can_undo=False,
        second_look=(),
        seen=False,
        job=session.job,
    )
    first_run = session.run is None
    session = replace(session, run=run.id, kept_here=session.kept_here or kept_here)
    if first_run:
        session = _with_copy(session, payload.get("workspace"))
    started = replace(
        fold,
        session=session,
        run=run,
        run_events=(event,),
        reply=None,
        steps={},
        said=(),
        older_undoable=_with_older(fold),
        once_kept=fold.once_kept or kept_here,
        # What you go on from, you have read.
        found_runs=fold.found_runs if trigger == FOUND else (),
    )
    changes = (records.RunChange(run=run), records.SessionChange(session=session))
    return Folded(started, changes, True)


def model_request(fold: SessionFold, event: Event) -> Folded | None:
    """Say how much the run's model thinks, as its newest call was told."""
    run = _own_run(fold, event)
    thinking = event.payload.get("thinking")
    if run is None or (
        thinking is not None and thinking not in records.THINKING_VALUES
    ):
        return None
    if thinking == run.thinking:
        return Folded(fold, (), True)
    return _with_run(fold, replace(run, thinking=thinking))


def model_response(fold: SessionFold, event: Event) -> Folded | None:
    """Keep the reply's calls and the words beside them, for the steps they make.

    The run's totals are given again.
    """
    if _own_run(fold, event) is None:
        return None
    try:
        reply = from_stored(Reply, event.payload)
    except ValueError:
        return None
    calls = tool_calls(reply)
    newest = NewestReply(
        seq=event.seq,
        calls=calls,
        said=said_beside_calls(reply),
        last_words="" if calls else final_text(reply),
    )
    return totals_moved(replace(fold, reply=newest, steps={}), event)


def account_picked(fold: SessionFold, event: Event) -> Folded | None:
    """Keep the account a call of the newest reply was given, for its question."""
    reply = fold.reply
    if reply is None or _own_run(fold, event) is None:
        return None
    try:
        pick = pick_of(event)
    except ValueError:
        return None
    picked = replace(reply, picks={**reply.picks, pick.call_id: pick})
    return Folded(replace(fold, reply=picked), (), True)


def route_decided(fold: SessionFold, event: Event) -> Folded | None:
    """Give the totals again after the run chose a model, which may move it up.

    Its first choice is when it had a model to call.
    """
    run = _own_run(fold, event)
    reason, model = event.payload.get("reason"), event.payload.get("model")
    if run is None or not isinstance(reason, str) or not isinstance(model, str):
        return None
    run = replace(run, model_chosen_at=run.model_chosen_at or event.at)
    return totals_moved(replace(fold, run=run), event)


def totals_moved(fold: SessionFold, event: Event) -> Folded | None:
    """Give the run's totals again, after a reply, a summary or a choice of model."""
    run = _own_run(fold, event)
    if run is None:
        return None
    run = replace(run, totals=_totals(fold))
    return Folded(replace(fold, run=run), (records.RunChange(run=run),), True)


def limit_hit(fold: SessionFold, event: Event) -> Folded | None:
    """Set the limit the run stopped at."""
    run = _own_run(fold, event)
    limit = event.payload.get("limit")
    used, allowed = event.payload.get("used"), event.payload.get("allowed")
    if run is None or not isinstance(limit, str):
        return None
    if not _whole(used) or not _whole(allowed):
        return None
    assert isinstance(used, int) and isinstance(allowed, int)
    hit = records.LimitHit(limit=limit, used=used, allowed=allowed)
    return _with_run(fold, replace(run, limit=hit))


def cancelled(fold: SessionFold, event: Event) -> Folded | None:
    """Say the run was stopped, before its end is saved."""
    run = _own_run(fold, event)
    if run is None:
        return None
    return _with_run(fold, replace(run, reason="cancelled"))


def check_verdict(fold: SessionFold, event: Event) -> Folded | None:
    """Set the check's verdict on the run."""
    run = _own_run(fold, event)
    check, check_hash = event.payload.get("check_id"), event.payload.get("check_hash")
    tainted = event.payload.get("tainted")
    if run is None or not isinstance(check, str) or not isinstance(check_hash, str):
        return None
    try:
        verdict = from_stored(CheckVerdict, event.payload)
    except ValueError:
        return None
    found = records.Verdict(
        outcome=verdict.outcome,
        strength=verdict.strength,
        measured=verdict.measured,
        check=check,
        check_hash=check_hash,
        read_outside=tainted is True,
        evidence=tuple(
            records.Evidence(
                evidence_kind=one.kind,
                # A check's note is the harness's own; anything else it
                # looked at came from the run's work.
                text=marked(one.text, "harness" if one.kind == "note" else "outside"),
                ref=one.ref,
            )
            for one in verdict.evidence
        ),
    )
    return _with_run(fold, replace(run, verdict=found))


def workspace_saved(fold: SessionFold, event: Event) -> Folded | None:
    """Set what the run's tests said of the copy, now that its files are saved.

    A result on other files is dropped: the run changed the copy after its
    tests, so they say nothing of the copy as it left it.
    """
    run = _own_run(fold, event)
    if run is None:
        return None
    try:
        tests = _newest_tests(fold.run_events)
    except ValueError:
        return None
    result = None
    if tests is not None and tests.tree == event.payload.get("tree"):
        said = tests_said(tests)
        result = records.TestsResult(
            outcome=tests.outcome,
            said=None if said is None else marked(said, "harness"),
        )
    if result == run.tests:
        return Folded(fold, (), True)
    return _with_run(fold, replace(run, tests=result))


def _newest_tests(run_events: Sequence[Event]) -> TestsOnTree | None:
    # The newest result a tests tool of this run gave.
    for event in reversed(run_events):
        if event.type == TOOL_RESULT and "tests" in event.payload:
            return from_stored(TestsOnTree, event.payload["tests"])
    return None


def run_end(fold: SessionFold, event: Event) -> Folded | None:
    """End the run, and with it any question it still had open.

    The session's run keeps naming it: the field is its open run, or else
    its newest.
    """
    run = _own_run(fold, event)
    reason, detail = event.payload.get("reason"), event.payload.get("detail")
    session = fold.session
    if run is None or session is None or reason not in records.RUN_REASON_VALUES:
        return None
    if not isinstance(detail, str):
        return None
    run = replace(
        run,
        state="ended",
        ended_at=event.at,
        reason=reason,
        detail=_end_words(reason, detail),
        trouble=_trouble(detail),
        totals=_totals(fold),
        second_look=_second_looks(event.payload.get("second_look"), run.attempt),
        can_undo=can_undo(fold, run.id),
        job_ending=_job_ending(event.payload.get("job_ending")),
        # It ended to ask you something, so there was no work to check yet.
        verdict=None if detail == ASKED else run.verdict,
    )
    job_run = run if run.trigger in JOB_TRIGGERS else fold.job_run
    ended = _with_found(replace(fold, run=run, job_run=job_run), run)
    changes: list[records.Change] = [records.RunChange(run=run)]
    if ended.question is not None:
        closed = end_question(ended, "run_ended", event.at)
        ended = closed.fold
        changes.extend(closed.changes)
    else:
        changes.append(records.SessionChange(session=session))
    return Folded(ended, tuple(changes), True)


def _with_found(fold: SessionFold, run: records.Run) -> SessionFold:
    # What a check found comes into the chat by itself, so it never hides how the
    # chat's own run ended, nor what an earlier finding left you to do.
    if run.trigger != FOUND:
        return replace(fold, own_run=run)
    if run.job_ending is None or run.job_ending.user_must is None:
        return fold
    return replace(fold, found_runs=(*fold.found_runs, run))


def _job_ending(saved: JsonValue) -> records.JobEnding | None:
    if saved is None:
        return None
    said = from_stored(JobEnding, saved)
    yours = is_yours_to_do(said)
    return records.JobEnding(
        ending=said.ending,
        headline=marked(said.headline, "model"),
        user_must=marked(said.user_must, "model") if yours else None,
        otherwise=marked(said.otherwise, "model") if yours else None,
        over=said.over,
    )


def _trouble(detail: str) -> records.RunTrouble | None:
    # Only a failed run is saved with one of these details.
    if detail in _TROUBLES:
        return _TROUBLES[detail]
    return "model_failed" if detail.startswith("model_") else None


def _end_words(reason: records.RunReason, detail: str) -> records.MarkedText | None:
    # The harness saves why a run ended as a code, such as `daily_cap`,
    # which the owner reads as a sentence. A run that ends done saves no
    # detail: its reply says how it ended.
    if reason == "done" or not detail:
        return None
    return marked(f"The run ended because {why_it_ended(reason, detail)}.", "harness")


def _second_looks(saved: JsonValue, attempt: int) -> tuple[records.SecondLook, ...]:
    # The saved reasons a run is worth a second look, each with its line.
    # An entry this code cannot read, or a reason it has no line for, is
    # left out rather than shown wrong.
    if not isinstance(saved, list):
        return ()
    looks: list[records.SecondLook] = []
    for entry in saved:
        reason = entry.get("reason") if isinstance(entry, dict) else None
        step = entry.get("step") if isinstance(entry, dict) else None
        known: records.SecondLookReason | None = next(
            (one for one in records.SECOND_LOOK_REASON_VALUES if one == reason), None
        )
        line = _repairs(attempt) if known == "after_repair" else _LINES.get(known)
        if known is None or line is None:
            continue
        looks.append(
            records.SecondLook(
                reason=known,
                line=marked(line, "harness"),
                step=step if isinstance(step, str) else None,
            )
        )
    return tuple(looks)


def _repairs(attempt: int) -> str:
    return f"Passed after {attempt} repair{'' if attempt == 1 else 's'}."


def run_seen(fold: SessionFold, event: Event) -> Folded | None:
    """Mark the session's run seen, when the owner's mark names it.

    The fold sends only the session's newest run. An older run the mark
    names is marked by the timeline, which holds every run of the session.
    An older run the fold keeps to send again is marked here too, so it is
    sent as it now is. So is the job's newest run, which stays in the list of
    what needs you while a follow-up of it is the newest, and the chat's own
    before a check told what it found.
    """
    named = seen_runs(event)
    older = {
        run_id: replace(run, seen=True) if run_id in named else run
        for run_id, run in fold.older_undoable.items()
    }
    marked_older = replace(
        fold,
        older_undoable=older,
        job_run=_seen_in(named, fold.job_run),
        own_run=_seen_in(named, fold.own_run),
        found_runs=tuple(run for run in fold.found_runs if run.id not in named),
    )
    run = fold.run
    if run is None or run.seen or run.id not in named:
        return None if marked_older == fold else Folded(marked_older, (), True)
    return _with_run(marked_older, replace(run, seen=True))


def _seen_in(named: frozenset[str], run: records.Run | None) -> records.Run | None:
    return replace(run, seen=True) if run is not None and run.id in named else run


def seen_runs(event: Event) -> frozenset[str]:
    """Give the runs a `run_seen` names, leaving out any that is not a run's id."""
    runs = event.payload.get("runs")
    if not isinstance(runs, list):
        return frozenset()
    return frozenset(run for run in runs if isinstance(run, str))


def _with_older(fold: SessionFold) -> Mapping[records.RunId, records.Run]:
    # The run a new one follows becomes an older run: it is kept while an
    # undo could still put its changes back.
    run = fold.run
    if run is None or not run.can_undo:
        return fold.older_undoable
    return {**fold.older_undoable, run.id: run}


def _own_run(fold: SessionFold, event: Event) -> records.Run | None:
    # An event of a run belongs to the session's newest run. One of another
    # run, or with no run open, cannot be placed.
    run = fold.run
    if run is None or event.run_id != run.id or run.state == "ended":
        return None
    return run


def _whole(value: JsonValue) -> bool:
    # A whole number, and not a bool, which Python counts as one.
    return isinstance(value, int) and not isinstance(value, bool)


def _with_run(fold: SessionFold, run: records.Run) -> Folded:
    return Folded(replace(fold, run=run), (records.RunChange(run=run),), True)


def _totals(fold: SessionFold) -> records.RunTotals | None:
    # The totals are summed as the day's report sums them, by its own
    # reader. The money of its sub-runs is added: the run pays for them.
    summary = run_summary(fold.run_events)
    if summary is None:
        return None
    tokens = summary.tokens
    helpers = sub_runs_cost(fold.run_events)
    own = summary.micro_dollars
    return records.RunTotals(
        steps=summary.steps,
        tool_calls=summary.tool_calls,
        tokens_in=tokens.uncached + tokens.read + tokens.written,
        tokens_cached=tokens.read,
        tokens_cache_written=tokens.written,
        tokens_out=tokens.output,
        cost=None if own is None else own + helpers,
        cost_at_least=summary.least_micro_dollars + helpers,
        # A run that cost nothing, as on the model on this Mac, saved nothing.
        cache_saved=summary.cache_saved if own else None,
        models=summary.models_called,
        moved_up=summary.escalated,
        took_over=summary.took_over,
        skills=summary.skills_loaded,
    )


def _with_copy(session: records.Session, copy: JsonValue) -> records.Session:
    # The copy a session's first run works in names the session's kind, but
    # only for a session that is no job, helper or service's own.
    if not isinstance(copy, dict):
        return session
    found = copy.get("workspace_id")
    kind = session.session_kind
    if kind == "chat":
        kind = "review" if copy.get("mode") == _REVIEW else "coding"
    workspace_id = found if isinstance(found, str) else None
    return replace(session, session_kind=kind, workspace=workspace_id)
