"""Why a run's whole reply is given back to the model instead of to you. Pure.

A model can stop before the work is done and write as if it were: it opens
your calendar, looks at nothing in it, and says you have no concert, or it
says an event was added and never adds it. The log and the effect ledger
show both, whatever the reply says, so it is they that decide, and the
model is told what they hold. They also show a job's run that ends without
saying how the job went, which is asked for it.
"""

import json
from collections.abc import Sequence

from lamplighter.core import harness_texts
from lamplighter.core.accounts import is_connector_name
from lamplighter.core.asking_checks import Heard, wrong_days
from lamplighter.core.claimed_change import reply_differs
from lamplighter.core.comment_end import last_kept
from lamplighter.core.comment_texts import NOTHING_CHANGED_YET
from lamplighter.core.connector_grant import app_opened_by
from lamplighter.core.day_words import day_names, days_dated, days_named, wrong_weekdays
from lamplighter.core.limits import near_a_limit
from lamplighter.core.look_ending import how_it_went
from lamplighter.core.run_changes import changed_by_run
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import RunView
from lamplighter.ports import Effect, Event

# The tools that write what a job is to do. Their names are written here too,
# since core imports neither an adapter nor the app.
SET_UP_CHECK = "set_up_check"
OFFER_FROM_NOW_ON = "offer_from_now_on"
CHANGE_JOB = "change_job"
_WRITE_JOBS = ("propose_job", CHANGE_JOB, SET_UP_CHECK, "change_check")
# After a call of one of these somebody will tell you, or you said no to it.
_SEES_TO_IT = (*_WRITE_JOBS, "set_reminder")


def why_sent_back(
    text: str,
    view: RunView,
    spec: RunSpec,
    effects: Sequence[Effect],
    heard: Heard,
    asked_to_be_told: bool = False,
    may_last_for: str | None = None,
) -> str | None:
    """Give the note a whole reply goes back to the model with, or None.

    `text` is what the run would tell you, and `effects` are the session's
    rows. A reply goes back when the run opened an account and looked in
    none, or when the reply says something was changed and nothing was. A
    rehearsal's changes are never made, and its model is told to go on as far
    as it can without them, so what it says of them is left alone. A comment's
    change is saved after its run, so its reply goes back when it kept no new
    text, unless it is near a limit. A job's
    own run goes back when it never said how the job went, unless it is near a
    limit. `heard` is what the days the reply names are held against.
    `asked_to_be_told` says that you may have asked to be told of what is yet to
    come, and that the run can set that up. `may_last_for` is the job whose every
    run your wish may be meant for, when you didn't say so.
    """
    reasons: list[str] = []
    unread = opened_and_not_used(view, spec)
    if unread:
        reasons.append(harness_texts.opened_and_not_used(unread))
    if spec.kind not in ("shadow", "comment") and reply_differs(text, view, effects):
        reasons.append(harness_texts.CLAIMED_AND_NOT_DONE)
    if spec.kind == "comment" and _kept_no_change(view, spec):
        reasons.append(NOTHING_CHANGED_YET)
    if asked_to_be_told and _nobody_would_tell(text, view):
        reasons.append(harness_texts.NOBODY_WOULD_TELL)
    if may_last_for is not None and not _saw_to_the_job(view):
        reasons.append(harness_texts.may_last(may_last_for))
    days = _days_look_wrong(text, view, effects, heard)
    if days is not None:
        reasons.append(harness_texts.wrong_day_said(days))
    if _never_said_how_it_went(view, spec):
        look = spec.look is not None
        reasons.append(
            harness_texts.LOOK_END_UNSAID if look else harness_texts.JOB_END_UNSAID
        )
    return harness_texts.sent_back(reasons) if reasons else None


def is_only_how_it_went(note: str) -> bool:
    """Say whether a reply went back only as its job's run never said how it went."""
    return note == harness_texts.sent_back((harness_texts.JOB_END_UNSAID,))


def _days_look_wrong(
    text: str, view: RunView, effects: Sequence[Effect], heard: Heard
) -> str | None:
    # A date with another day's name is wrong wherever it stands. A day from
    # nowhere counts only after a change: a reply to a plain question may know
    # by itself that Easter Monday is a Monday.
    changed = changed_by_run(view, effects)
    if not changed:
        wrong = wrong_weekdays(text, heard.today)
        return f"{'. '.join(wrong)}." if wrong else None
    wrong = wrong_days(text, heard)
    if wrong is not None:
        return wrong
    dated = [days_dated(json.dumps(each.args), heard.today) for each in changed]
    dated = [days for days in dated if days]
    named = days_named(text)
    if len(dated) != 1 or not named or named & dated[0]:
        return None
    return f"The change you made is on {' or '.join(day_names(dated[0]))}."


def _saw_to_the_job(view: RunView) -> bool:
    # A change you said no to counts: you were asked, and it is settled.
    settles = (CHANGE_JOB, OFFER_FROM_NOW_ON)
    return any(call.key[0] in settles and not call.refused for call in view.calls)


def _nobody_would_tell(text: str, view: RunView) -> bool:
    # A reply that asks you something goes on once you have answered.
    asks = text.rstrip().endswith("?")
    return not asks and all(call.key[0] not in _SEES_TO_IT for call in view.calls)


def _kept_no_change(view: RunView, spec: RunSpec) -> bool:
    # Also after an answer that is right as it is. Whether a comment wants a change
    # only a model can tell, and asking it again costs one short reply. Making the
    # change takes two, and a run with too little left would lose the reply it has.
    return last_kept(view.calls) is None and not near_a_limit(view, spec)


def _never_said_how_it_went(view: RunView, spec: RunSpec) -> bool:
    # Saying it takes a call and then the reply again. A run with too little
    # left for both would lose the reply it has, which matters more.
    return (
        spec.for_job
        and how_it_went(view.calls, spec) is None
        and not near_a_limit(view, spec)
    )


def opened_and_not_used(view: RunView, spec: RunSpec) -> tuple[str, ...]:
    """Give the tools the run opened accounts with, if it then looked in none.

    A run that looked in one account may have found its answer there, so one
    it opened beside it and left alone says nothing. A call of an account's
    own tool counts as a look whatever came of it: the model was told what
    went wrong. A run that proposed a job opened the account for the job to
    use, and its reply is about the job.
    """
    used = [call.key[0] for call in view.calls]
    if any(name in _WRITE_JOBS or is_connector_name(name) for name in used):
        return ()
    opened = [
        call.key[0]
        for call in view.calls
        if not call.is_error
        and app_opened_by(call.key[0], spec.connector_sets) is not None
    ]
    return tuple(dict.fromkeys(opened))


def sent_back_note(event: Event) -> str:
    """Give the note a saved `reply_sent_back` holds, as the model reads it.

    It is saved with the event, so a later change of its words never
    changes a request the session already made.
    """
    note = event.payload.get("note")
    if not isinstance(note, str):
        raise ValueError("a reply_sent_back holds its note")
    return note
