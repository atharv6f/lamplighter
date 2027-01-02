"""Whether a skill you chose may go where your message or your job goes.

A skill a chat on this Mac wrote is read by no other model until you let it out. The
app lets it out with `skill.let_out` as you choose it, and only then sends.
"""

from lamplighter.app.draft_in_use import version_now
from lamplighter.app.link.configs import version_stores
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.kept_here import Reach, starts_here
from lamplighter.app.skill_draft import is_kept, open_skills
from lamplighter.app.skill_history import skill_texts
from lamplighter.ports import Failure, JsonObject, ScheduledJob
from lamplighter.ports.owner_link import Refusal, refusal

PICKED_STAYS = (
    "That skill can be used only by models on this Mac, and this chat's model isn't"
    " on it. Nothing was sent."
)
JOBS_STAYS = (
    "The skill {} can be used only by models on this Mac, and this job's model isn't"
    " on it. Allow other models on the skill's page."
)


async def why_not_picked(
    context: LinkContext, skill: str | None, reach: Reach
) -> Refusal | Failure | None:
    """Refuse a message with a skill you picked that its model may not read whole."""
    if skill is None or reach.kept:
        return None
    record = await _in_use(context)
    if record is None or isinstance(record, Failure):
        return record
    text = skill_texts(record).get(skill)
    if text is None or not is_kept(text):
        return None
    return refusal("goes_out", PICKED_STAYS)


async def why_not_chosen(
    context: LinkContext, job: ScheduledJob
) -> Refusal | Failure | None:
    """Refuse a job with a skill of which its model may read nothing.

    A job on a model elsewhere goes on with the skill's last text for every model,
    where there is one.
    """
    skill = job.skill
    if skill is None or job.kept_here:
        return None
    here = await starts_here(context, job.model)
    if isinstance(here, Failure):
        return here
    if here:
        return None
    record = await _in_use(context)
    if record is None or isinstance(record, Failure):
        return record
    if skill not in skill_texts(record) or skill in open_skills(record):
        return None
    return refusal("goes_out", JOBS_STAYS.format(skill))


async def _in_use(context: LinkContext) -> JsonObject | None | Failure:
    now = await version_now(version_stores(context))
    return now if isinstance(now, Failure) else now.active
