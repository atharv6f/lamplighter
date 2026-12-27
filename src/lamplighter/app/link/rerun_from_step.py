"""`rerun.from_step`: carry a stored run on from one model call, in rehearsal.

The act saves the re-run's brief in the inbox with its long work, in one
transaction, as a rehearsal of a job does. The workers carry it on in a
session of its own, which sees the first run's events before that call
and saves only its own. Its run takes the config in use and makes its
reads, and the policy skips every change. The work waits for the run's
end and gives what it showed.
"""

from collections.abc import Mapping, Sequence

from lamplighter.app.chosen_routes import on_this_mac
from lamplighter.app.link.act_runner import ActRow, Plan, Started
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.job_rehearsing import (
    JobRehearsing,
    cap_reached,
    no_local_model,
)
from lamplighter.app.link.long_work import Progress
from lamplighter.app.link.rehearsal_wait import rehearsal_shown
from lamplighter.app.link.wire_reruns import RerunParts
from lamplighter.core.event_types import COMPACTION, MODEL_RESPONSE, SESSION_STARTED
from lamplighter.core.from_step import (
    FromStep,
    calls_of,
    events_before,
    from_step_inbound,
    from_step_key,
    stays_on_this_mac,
)
from lamplighter.core.link import Difference, marked
from lamplighter.core.link.levels_reruns import MODEL, PAID
from lamplighter.core.rehearsals import rehearsed_key
from lamplighter.core.status_text import job_name_of
from lamplighter.ports import (
    RUN_STARTED,
    ActChange,
    Event,
    Failure,
    utc_text,
)
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import RerunFromStepParams

NO_RUN = "No run has that id."
BAD_STEP = "step: must be 1 or more."
NO_STEP = "This run made {count} model calls."
A_REHEARSAL = "A rehearsal is not run again: run again the run it rehearses."
A_HELPER = "A helper's run is run again only with the run that started it."
A_COPY = (
    "A run in a copy of a repository is not run again: the copy's files at"
    " that step are gone."
)
LOCAL_MODEL_DOWN = (
    "This run was private, or you keep all work on this Mac, so it runs again"
    " only on a model of this Mac, and none is up."
)
FIRST_RUN_GONE = "The run left the record before its re-run started."
NOT_HERE = "This service does not run anything again."
# The models a re-run may ask: those of the config in use.
IN_USE = "the models in use"


async def rerun_from_step(
    context: LinkContext, params: RerunFromStepParams, client: str
) -> Plan | Refusal | Failure:
    """Plan a re-run of the run from its `step`th model call, in rehearsal.

    A run of a private session, or asked to use only the model on this Mac,
    runs again only on a model of this Mac, as does any while you keep all
    work on this Mac. When a paid model may be asked, a press challenge
    comes first, whose line says what the rest of the run cost when it ran.
    """
    del client
    asker = context.own.get(RerunParts).asker
    if asker is None:
        return refusal("not_offered", NOT_HERE)
    rehearsing = context.own.get(JobRehearsing)
    found = await _first_run(context, params)
    if isinstance(found, Refusal | Failure):
        return found
    here = stays_on_this_mac(found, params.run) or asker.keep_here()
    cannot = await cap_reached(context, rehearsing, here, None)
    if cannot is None and here:
        cannot = await no_local_model(rehearsing, LOCAL_MODEL_DOWN)
    if cannot is not None:
        return cannot
    paid = not here and not all(on_this_mac(entry) for entry in asker.entries)
    second = context.clock.now().replace(microsecond=0)
    key = from_step_key(_label(found), second, FromStep(params.run, params.step))
    brief = from_step_inbound(key, utc_text(context.clock.now()), here)

    async def work(progress: Progress) -> JsonValue | Refusal | Failure:
        return await rehearsal_shown(
            context, rehearsing, brief, FIRST_RUN_GONE, progress
        )

    return Plan(
        Started(work, ActChange(accept=(brief,))),
        state=key,
        differences=(Difference(MODEL, None, IN_USE),),
        facts={PAID: paid},
        statement=(marked(_rest_cost(found, params), "harness"),) if paid else (),
    )


async def _first_run(
    context: LinkContext, params: RerunFromStepParams
) -> Sequence[Event] | Refusal | Failure:
    # The first run's session's log, once the run is one that can run
    # again from that step.
    if params.step < 1:
        return refusal("bad_request", BAD_STEP)
    session_id = await context.log.session_of_run(params.run)
    if isinstance(session_id, Failure):
        return session_id
    if session_id is None:
        return refusal("no_such", NO_RUN)
    events = await context.log.read(session_id, 0)
    if isinstance(events, Failure):
        return events
    kept = _kind_kept(events, params.run)
    if kept is not None:
        return kept
    if events_before(events, FromStep(params.run, params.step)) is None:
        count = len(calls_of(events, params.run))
        return refusal("no_such", NO_STEP.format(count=count))
    return events


def _kind_kept(events: Sequence[Event], run_id: str) -> Refusal | None:
    # A rehearsal, a helper or a run in a copy cannot be seen again as it
    # was at that step, so none is run again.
    if rehearsed_key(events) is not None:
        return refusal("not_offered", A_REHEARSAL)
    first = next((e for e in events if e.type == SESSION_STARTED), None)
    if first is not None and first.payload.get("parent") is not None:
        return refusal("not_offered", A_HELPER)
    for event in events:
        if event.type == RUN_STARTED and event.run_id == run_id:
            if "workspace" in event.payload:
                return refusal("not_offered", A_COPY)
            return None
    return refusal("no_such", NO_RUN)


def _label(events: Sequence[Event]) -> str:
    # The name the re-run's session is filed under: the first run's job,
    # or for a run that is no job's, the first run's session.
    job = job_name_of(events)
    return job.job_id if job is not None else events[0].session_id


def _rest_cost(events: Sequence[Event], params: RerunFromStepParams) -> str:
    # What the run's calls from the step on cost when it ran: the best
    # guess there is of what running them again costs.
    asked = calls_of(events, params.run)[params.step - 1 :]
    causes = {request.event_id for request in asked}
    known = [
        cost
        for event in events
        if event.type in (MODEL_RESPONSE, COMPACTION) and event.cause in causes
        for cost in (event.payload.get("cost_micro_dollars"),)
        if isinstance(cost, int)
    ]
    # A call with no reply saved, or no price, leaves the sum unknown.
    if len(known) != len(asked):
        return (
            "This may ask a paid model. What the run cost from this step on"
            " is not known."
        )
    return (
        "This may ask a paid model. From this step on the run cost"
        f" ${sum(known) / 1_000_000:.4f} when it ran; running it again costs about"
        " the same."
    )


ACTS: Mapping[str, ActRow] = {"rerun.from_step": ActRow(handler=rerun_from_step)}
