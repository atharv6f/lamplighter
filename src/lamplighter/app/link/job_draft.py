"""Drafting a job from the form: the job as it would be, with a check if you want one.

A check is drafted only when the form asks for one, so any other draft
asks no model and is made at once. A model of the route a run of the job
would take drafts the check and its planted cases, and the check is tried
on them, as a try of any check is. That draft is made in a folder
no read takes, and renamed into place whole, so a kill leaves no half
draft to show. No job is changed until `job.save`. When every check the
model drafts breaks a rule or fails a run that did well, the job is drafted
with none of its own. A coding job gets no check: its repository's tests
judge it.
"""

import asyncio
import dataclasses
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from lamplighter.adapters.script_check import (
    measured_path,
    remove_folder,
    script_path,
)
from lamplighter.app.check_drafting import (
    ask_drafter,
    drafted_check_name,
    drafter_ladder,
    write_drafted,
)
from lamplighter.app.check_plant import Planted, Planting, plant_cases
from lamplighter.app.config import Config
from lamplighter.app.job_drafts import (
    StoredDraft,
    checks_of,
    making_folder,
    put_in_place,
    read_drafts,
    remove_draft,
    remove_unfinished,
    write_draft,
    write_draft_file,
)
from lamplighter.app.link.act_runner import ActRow, Plan, Started
from lamplighter.app.link.checks_parts import ChecksParts
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.drafts_shown import draft_shown, is_saved
from lamplighter.app.link.job_drafting import JobDrafting
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.app.link.kept_here import starts_here
from lamplighter.app.link.long_work import Progress
from lamplighter.app.link.saved_job import job_with_a_page
from lamplighter.app.link.skill_reach import why_not_chosen
from lamplighter.app.planted_cases import planted_folder
from lamplighter.core import (
    DraftedCheck,
    JobRunTools,
    check_draft_request,
    check_redraft_request,
    form_job,
    got_wrong_problem,
    job_run_tools,
    new_job_id,
    read_check_draft,
)
from lamplighter.core.deleted_session import service_session_started
from lamplighter.core.event_types import READ_VERSION, SPEND_NOTED
from lamplighter.core.job_kept import needs_your_yes, sent_out
from lamplighter.core.job_settings import model_problem, repo_problem
from lamplighter.core.reply import Reply
from lamplighter.ports import (
    ActChange,
    ErrorEvent,
    Failure,
    ModelProfile,
    ModelRequest,
    NewEvent,
    SavedJob,
    ScheduledJob,
    ServiceEvents,
    job_hash,
    job_json,
    owner_wire,
    utc_text,
)
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import JobDraftParams, JobForm

NO_NAME = "A new job needs a name with a letter or a digit in it."
NO_ZONE = "Set your time zone first: a job's times are read in it."
GOES_OUT = (
    "What this job has done stays on this Mac, and that model isn't on it. Say yes"
    " to send it there."
)
CAP_REACHED = "Today's limit is reached, so no model drafts a check until tomorrow."
NO_MODEL = "No model of the job's route is answering, so no check can be drafted."
NO_CONFIG = "No config is in use, so no model is set up to draft the check."
NO_MODELS = "No config is in use, so there is no model to give the job."
NO_SKILL = "No skill named {} is in use."
NOT_SO = "The job can't be so: {}."
NOT_ANSWERED = "The model {} did not answer, so no check was drafted."
NOT_TRIED = "The drafted check could not be tried on its cases:"
AGAIN = "Draft it again."
NO_FAIR_CHECK = "No good check could be drafted, so the job stays as it is."
WAITING = "Waiting for another draft to be made."
ASKING = "Asking a model to draft the check."
ASKING_AGAIN = "Asking the model again, with why its check was refused."
ASKING_AGAIN_GOT_WRONG = (
    "Asking the model again, with the planted cases its check got wrong."
)
# The first draft and two to mend it. Each takes a model on this Mac a minute or
# two, and one that is still wrong after them is not likely to come right.
MOST_DRAFTS = 3
# What a note of a drafter's spend names as the work that spent it.
SPENT_BY = "job.draft"


@dataclass(frozen=True, slots=True)
class _Form:
    """The job the form makes, and where it comes from.

    `needs_check` says that a check is to be drafted for it, and
    `dollars_spent` that the day's dollars are at their cap, so only a model
    on this Mac may draft it.
    `new_skill` is the skill it gives a job that did not have it, or None, and
    `new_model` says that it gives the job a model it did not have.
    """

    job: ScheduledJob
    replaces: str | None
    needs_check: bool
    new_skill: str | None
    new_model: bool
    dollars_spent: bool = False


async def job_draft(
    context: LinkContext, params: JobDraftParams, client: str
) -> Plan | Refusal | Failure:
    """Start drafting the job the form makes, once the form is known to make one.

    A job kept on this Mac that would go to a model elsewhere is refused
    without your yes. So is a draft whose check only a paid model could draft
    on a day whose dollars are spent, and one that needs a check on a day
    whose runs are used up.
    """
    parts = context.own.get(JobsParts)
    drafting = context.own.get(JobDrafting)
    formed = await _formed(parts, drafting, params)
    if isinstance(formed, _Form):
        formed = await _kept_or_sent(context, formed, params.form.send_out is True)
    if not isinstance(formed, _Form):
        return formed
    unknown = await _skill_refused(context, drafting, formed)
    if unknown is None and formed.new_model:
        unknown = await _model_refused(drafting, formed.job)
    if unknown is not None:
        return unknown
    if formed.needs_check:
        within = await _within_the_caps(context, formed)
        if not isinstance(within, _Form):
            return within
        formed = within

    async def work(progress: Progress) -> JsonValue | Refusal | Failure:
        if not formed.needs_check:
            return await _at_once(context, formed)
        if drafting.one_at_a_time.locked():
            await progress.step(None, None, WAITING)
        async with drafting.one_at_a_time:
            return await _drafted(context, formed, progress)

    return Plan(Started(work), state=params.request_id)


async def _kept_or_sent(
    context: LinkContext, formed: _Form, send_out: bool
) -> _Form | Refusal | Failure:
    # The form's job, kept on this Mac when it was or when its runs start here,
    # or sent out by your yes. Its check is drafted by the same rule.
    job = formed.job
    here = await starts_here(context, job.model)
    if isinstance(here, Failure):
        return here
    if not needs_your_yes(job, here):
        kept = dataclasses.replace(job, kept_here=job.kept_here or here)
        return dataclasses.replace(formed, job=kept)
    if not send_out:
        return refusal("goes_out", GOES_OUT)
    return dataclasses.replace(formed, job=sent_out(job, context.clock.now()))


async def _within_the_caps(
    context: LinkContext, formed: _Form
) -> _Form | Refusal | Failure:
    # The form as the day's caps let its check be drafted.
    drafting = context.own.get(JobDrafting)
    reached = await drafting.caps()
    if isinstance(reached, Failure):
        return reached
    if reached.runs is not None:
        return refusal("cap_reached", CAP_REACHED)
    if reached.micro_dollars is None:
        return formed
    config = await _config_in_use(drafting, refusal("local_model_down", NO_CONFIG))
    if not isinstance(config, Config):
        return config
    formed = dataclasses.replace(formed, dollars_spent=True)
    if not _ladder(context, config, formed):
        return refusal("cap_reached", CAP_REACHED)
    return formed


def _ladder(context: LinkContext, config: Config, formed: _Form) -> tuple[str, ...]:
    # The models that may draft the check now. Your switch that keeps all
    # work on this Mac holds a draft as it holds a run.
    kept_here = formed.job.kept_here or context.settings.held.get().keep_here
    return drafter_ladder(config, kept_here, formed.dollars_spent)


async def _formed(
    parts: JobsParts, drafting: JobDrafting, params: JobDraftParams
) -> _Form | Refusal | Failure:
    # The job the form makes, against the jobs as they are saved now: a
    # change of the job of its id, or a new job under an id never used.
    if params.form.id is not None:
        found = await job_with_a_page(parts, params.form.id)
        if not isinstance(found, SavedJob):
            return found
        return _changed(parts, params.form, found.job)
    zone = drafting.zone()
    if zone is None:
        return refusal("bad_job", NO_ZONE)
    used = await parts.saved.used_ids()
    if isinstance(used, Failure):
        return used
    job_id = new_job_id(params.form.name or "", used)
    if job_id is None:
        return refusal("bad_job", NO_NAME)
    job = form_job(params.form, (job_id, None), zone)
    if isinstance(job, str):
        return refusal("bad_job", job)
    problem = repo_problem(job, parts.repos)
    if problem is not None:
        return refusal("bad_job", NOT_SO.format(problem))
    needs = params.form.draft_check is True and job.code is None
    return _Form(job, None, needs, job.skill, job.model is not None)


def _changed(parts: JobsParts, form: JobForm, before: ScheduledJob) -> _Form | Refusal:
    job = form_job(form, (before.id, before), before.zone)
    if isinstance(job, str):
        return refusal("bad_job", job)
    # An app sends back the skill, the model and the repository the job has
    # already. They are not asked about, so a job whose skill has gone can
    # still be given a new time.
    problem = None if job.code == before.code else repo_problem(job, parts.repos)
    if problem is not None:
        return refusal("bad_job", NOT_SO.format(problem))
    needs = form.draft_check is True and job.code is None
    new_skill = None if job.skill == before.skill else job.skill
    new_model = job.model != before.model
    return _Form(job, job_hash(job_json(before)), needs, new_skill, new_model)


async def _skill_refused(
    context: LinkContext, drafting: JobDrafting, formed: _Form
) -> Refusal | Failure | None:
    # A skill the form gives the job must be in use now, or every run of the
    # job would be refused. And its models must be able to read the one it has.
    stays = await why_not_chosen(context, formed.job)
    skill = formed.new_skill
    if stays is not None or skill is None:
        return stays
    config = await _config_in_use(drafting, refusal("bad_job", NO_SKILL.format(skill)))
    if not isinstance(config, Config):
        return config
    if any(each.name == skill for each in config.own.index_here()):
        return None
    return refusal("bad_job", NO_SKILL.format(skill))


async def _model_refused(
    drafting: JobDrafting, job: ScheduledJob
) -> Refusal | Failure | None:
    # A model the form gives the job must be one its runs can take, or every
    # run of the job would be refused.
    if job.model is None:
        return None
    config = await _config_in_use(drafting, refusal("bad_job", NO_MODELS))
    if not isinstance(config, Config):
        return config
    profiles = {entry.name: entry.profile for entry in config.models}
    problem = model_problem(job, profiles)
    return None if problem is None else refusal("bad_job", NOT_SO.format(problem))


async def _config_in_use(
    drafting: JobDrafting, with_none: Refusal
) -> Config | Refusal | Failure:
    # `with_none` is the refusal when no config is in use. One that cannot run
    # here has a model that is not set up, and any other failure is a store's.
    config = await drafting.config()
    if isinstance(config, Config):
        return config
    return with_none if config.kind == "needs_user" else _not_usable(config)


def _not_usable(failure: Failure) -> Refusal | Failure:
    # A config that cannot run here is said; a store's failure stays one.
    if failure.kind == "invalid_input":
        return refusal("local_model_down", failure.message)
    return failure


async def _at_once(context: LinkContext, formed: _Form) -> JsonValue | Failure:
    # A draft with no check of its own is one file, written whole, so it
    # needs no folder to be made in and never waits for a drafter's turn.
    draft = StoredDraft(
        context.own.get(JobDrafting).ids.new_id(),
        utc_text(context.clock.now()),
        formed.job,
        formed.replaces,
        None,
    )
    folder = context.own.get(JobsParts).folder
    try:
        await asyncio.to_thread(write_draft, folder, draft)
    except OSError as error:
        return _unreadable(error)
    return await _shown(context, draft)


async def _drafted(
    context: LinkContext, formed: _Form, progress: Progress
) -> JsonValue | Refusal | Failure:
    # Called with the drafts' lock held. Gives the draft as the link shows
    # it, or None when you cancelled, with nothing kept.
    parts = context.own.get(JobsParts)
    drafting = context.own.get(JobDrafting)
    saved = await parts.saved.all()
    if isinstance(saved, Failure):
        return saved
    tidied = await asyncio.to_thread(_tidied, parts, saved)
    if tidied is not None:
        return tidied
    draft_id = drafting.ids.new_id()
    made_at = utc_text(context.clock.now())
    making = making_folder(parts.folder, draft_id)
    made = await _check_made(context, formed, making, progress)
    if not isinstance(made, _Made):
        return made
    name = made.name
    if name is None and _changes_nothing(formed):
        return refusal("bad_request", NO_FAIR_CHECK)
    # The job names its drafted check, which `job.save` moves in with it.
    job = formed.job if name is None else dataclasses.replace(formed.job, check=name)
    draft = StoredDraft(draft_id, made_at, job, formed.replaces, name)
    try:
        await asyncio.to_thread(write_draft_file, making, draft)
        await asyncio.to_thread(put_in_place, parts.folder, draft_id)
    except OSError as error:
        return _unreadable(error)
    return await _shown(context, draft)


def _changes_nothing(formed: _Form) -> bool:
    # A job with no check of its own that only asked for one is left as it is
    # when none was drafted, so there would be nothing to save.
    return formed.replaces == job_hash(job_json(formed.job))


async def _shown(context: LinkContext, draft: StoredDraft) -> JsonValue | Failure:
    # The draft as the link shows it, beside the jobs as they are saved now.
    parts = context.own.get(JobsParts)
    saved = await parts.saved.all()
    if isinstance(saved, Failure):
        return saved
    shown = await draft_shown(
        parts.folder,
        context.own.get(ChecksParts),
        draft,
        (saved, context.clock.now()),
    )
    return shown if isinstance(shown, Failure) else owner_wire.to_wire(shown)


def _tidied(parts: JobsParts, saved: Sequence[SavedJob]) -> Failure | None:
    # Takes away what a kill left half made, and each draft saved since,
    # which `job.save` takes away itself unless a kill came first.
    try:
        remove_unfinished(parts.folder)
        for draft in read_drafts(parts.folder):
            if is_saved(draft, saved):
                remove_draft(parts.folder, draft.draft_id)
    except OSError as error:
        return _unreadable(error)
    return None


@dataclass(frozen=True, slots=True)
class _DraftingFor:
    """The job a check is drafted for, its run's tools, and the new draft's folder."""

    job: ScheduledJob
    tools: JobRunTools
    making: Path


@dataclass(frozen=True, slots=True)
class _Made:
    """The name of the check a draft has, or None when no fair one was drafted."""

    name: str | None


@dataclass(frozen=True, slots=True)
class _SentBack:
    """Why a drafted check goes back to the model, and its name if it was tried.

    `fair` says that it passed every planted case that is right.
    """

    problem: str
    tried: str | None
    fair: bool


async def _check_made(
    context: LinkContext, formed: _Form, making: Path, progress: Progress
) -> _Made | Refusal | Failure | None:
    # The check drafted and tried in the new draft's folder. One that breaks a
    # rule, or gets a planted case wrong, is sent back with why, since a model
    # often gets all but one thing right, and a fresh draft from nothing would
    # cost as much again.
    drafting = context.own.get(JobDrafting)
    config = await _config_in_use(drafting, refusal("local_model_down", NO_CONFIG))
    if not isinstance(config, Config):
        return config
    entries = await drafting.tools(config)
    if isinstance(entries, Failure):
        return _not_usable(entries)
    tools = job_run_tools(formed.job, entries)
    drafting_for = _DraftingFor(formed.job, tools, making)
    refused: tuple[Reply, _SentBack] | None = None
    newest: _SentBack | None = None
    for _ in range(MOST_DRAFTS):
        await progress.step(None, None, _asking(refused))
        request = partial(_drafter_request, drafting_for, refused)
        # Read again for each call, as the switch may have been set meanwhile.
        ladder = _ladder(context, config, formed)
        drafted = await _asked(context, config, ladder, progress, request)
        if not isinstance(drafted, Reply):
            return drafted
        earlier = None if newest is None else newest.tried
        tried = await _check_tried(context, drafting_for, drafted, earlier, progress)
        if not isinstance(tried, _SentBack):
            return tried
        refused = (drafted, tried)
        newest = newest if tried.tried is None else tried
    return await asyncio.to_thread(_still_wrong, checks_of(making), newest)


def _still_wrong(checks_dir: Path, newest: _SentBack | None) -> _Made | Failure:
    # What the draft has after the last try: `newest` is the last check that
    # was tried, None when each was refused before that.
    if newest is None or newest.tried is None:
        return _Made(None)
    if newest.fair:
        # It lets a wrong case pass. It is shown with that, for you to set up
        # or draft again, since what it does catch is worth having.
        return _Made(newest.tried)
    # A check that fails good work is worth less than none, so the job is
    # judged as one with no check of its own is, and the page says so.
    try:
        _given_way(checks_dir, newest.tried)
    except OSError as error:
        return _unreadable(error)
    return _Made(None)


def _asking(refused: tuple[Reply, _SentBack] | None) -> str:
    if refused is None:
        return ASKING
    return ASKING_AGAIN if refused[1].tried is None else ASKING_AGAIN_GOT_WRONG


def _drafter_request(
    drafting_for: _DraftingFor,
    refused: tuple[Reply, _SentBack] | None,
    profile: ModelProfile,
) -> ModelRequest:
    job, tools = drafting_for.job, drafting_for.tools
    if refused is None:
        return check_draft_request(job, tools, profile)
    reply, sent_back = refused
    return check_redraft_request(job, tools, profile, reply, sent_back.problem)


async def _check_tried(
    context: LinkContext,
    drafting_for: _DraftingFor,
    reply: Reply,
    earlier: str | None,
    progress: Progress,
) -> _Made | _SentBack | Refusal | Failure | None:
    # The check the reply drafts, once tried on its cases with none got wrong.
    # The check tried `earlier`, if any, gives way to it.
    checked = read_check_draft(reply, drafting_for.tools)
    if isinstance(checked, Failure):
        return _SentBack(checked.message, None, fair=False)
    name = drafted_check_name(drafting_for.job.id, checked.script)
    planted = await _tried(
        context, drafting_for.making, (name, checked), earlier, progress
    )
    if not isinstance(planted, Planted):
        return planted
    problem = got_wrong_problem(planted.body.cases, planted.said)
    if problem is None:
        return _Made(name)
    fair = planted.body.passed == planted.body.right
    return _SentBack(problem, name, fair)


async def _asked(
    context: LinkContext,
    config: Config,
    ladder: tuple[str, ...],
    progress: Progress,
    request: Callable[[ModelProfile], ModelRequest],
) -> Reply | Refusal | Failure | None:
    # The drafter's reply to one call, its spend noted whatever it is. None
    # when you cancelled meanwhile, which ends the call.
    drafted = await ask_drafter(
        config,
        context.own.get(JobDrafting).models,
        ladder,
        request,
        lambda: progress.cancel_asked,
    )
    if drafted is None:
        return refusal("local_model_down", NO_MODEL)
    noted = await _spend_noted(context, drafted.micro_dollars)
    if isinstance(noted, Failure):
        return noted
    if drafted.reply is None or progress.cancel_asked:
        return None
    if isinstance(drafted.reply.end, ErrorEvent):
        # The call itself failed, which says nothing of the job.
        return refusal("local_model_down", NOT_ANSWERED.format(drafted.model))
    return drafted.reply


async def _spend_noted(
    context: LinkContext, micro_dollars: int | None
) -> int | Failure:
    # Saved in the service's own session, where the day's caps count it.
    # A call with no price counts as one the day could not price.
    drafting = context.own.get(JobDrafting)
    at = utc_text(context.clock.now())
    payload: dict[str, JsonValue] = {
        "micro_dollars": micro_dollars,
        "runs": 0,
        "by": SPENT_BY,
    }
    noted = NewEvent(SPEND_NOTED, READ_VERSION[SPEND_NOTED], payload, at)
    change = ActChange(service=ServiceEvents(service_session_started(at), (noted,)))
    return await drafting.save(change)


async def _tried(
    context: LinkContext,
    making: Path,
    drafted: tuple[str, DraftedCheck],
    earlier: str | None,
    progress: Progress,
) -> Planted | Refusal | Failure | None:
    # Writes the check and its cases in the new draft's own checks folder,
    # in place of the one tried `earlier`, then runs it on each case there.
    drafting = context.own.get(JobDrafting)
    name, check = drafted
    checks_dir = checks_of(making)
    try:
        if earlier is not None:
            await asyncio.to_thread(_given_way, checks_dir, earlier)
        await asyncio.to_thread(write_drafted, checks_dir, name, check)
    except OSError as error:
        return _unreadable(error)
    running = drafting.running
    planting = Planting(
        checks_dir=checks_dir,
        scratch_dir=running.scratch_dir,
        check_in=lambda work: running.check_in(checks_dir, work),
        ledger=context.own.get(ChecksParts).ledger,
        clock=context.clock,
        ids=drafting.ids,
        code_revision=drafting.code_revision,
    )

    async def before_case(done: int, of: int) -> bool:
        await progress.step(done, of, f"Trying planted case {done + 1} of {of}.")
        return not progress.cancel_asked

    planted = await plant_cases(planting, name, before_case)
    if isinstance(planted, str):
        return refusal("bad_request", f"{NOT_TRIED} {planted} {AGAIN}")
    return planted


def _given_way(checks_dir: Path, name: str) -> None:
    # A draft keeps one check, so a second drafted check takes the place
    # of the first. It may have the same name, when only its cases changed.
    remove_folder(planted_folder(checks_dir, name), "A drafted check's cases")
    script_path(checks_dir, name).unlink(missing_ok=True)
    measured_path(checks_dir, name).unlink(missing_ok=True)


def _unreadable(error: OSError) -> Failure:
    return Failure(
        kind="unavailable",
        effect="none",
        message=f"A draft could not be read or written: {error.strerror}.",
        source=SPENT_BY,
    )


ACTS: Mapping[str, ActRow] = {"job.draft": ActRow(handler=job_draft)}
