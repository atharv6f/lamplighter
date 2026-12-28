"""The read `usage.view`: what some days took, for the Usage page."""

from datetime import date, timedelta

from lamplighter.app.config_parts import models_on_this_mac
from lamplighter.app.config_record import Draft
from lamplighter.app.draft_in_use import version_now
from lamplighter.app.link.configs import version_stores
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.folders import FolderParts
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.app.link.wire_usage import UsageParts
from lamplighter.app.look_at_use import use_names
from lamplighter.app.owner import told_zone
from lamplighter.core.link.use_page import UsePick, use_shown
from lamplighter.ports import Failure
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import UsageViewParams, UsageViewReturns

# The days before the last one of a week.
_WEEK = timedelta(days=6)


async def usage_view(
    context: LinkContext, params: UsageViewParams
) -> UsageViewReturns | Refusal | Failure:
    """Give what the days asked for took, and what of it took the most.

    The days are those of the times you are shown, which a limit on a day may
    not follow.
    """
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    zone = told_zone(context.settings.held.get())
    today = context.clock.now().astimezone(zone).date()
    pick = _pick(params, today)
    if isinstance(pick, Refusal):
        return pick
    tally = await context.own.get(UsageParts).use.caught_up()
    if isinstance(tally, Failure):
        return tally
    names = await use_names(
        context.own.get(JobsParts).saved, context.own.get(FolderParts).store, "you"
    )
    if isinstance(names, Failure):
        return names
    now = await version_now(version_stores(context))
    if isinstance(now, Failure):
        return now
    # Before the first config is put in use, runs follow your draft.
    draft = now.draft.record if isinstance(now.draft, Draft) else None
    here = models_on_this_mac(now.active or draft)
    shown = use_shown(tally, names, pick, zone, [str(each) for each in here])
    return UsageViewReturns(
        first=pick.first.isoformat(),
        last=pick.last.isoformat(),
        today=today.isoformat(),
        total=shown.total,
        days=shown.days,
        things=shown.things,
        folders=shown.folders,
        models=shown.models,
        at_pos=at_pos,
    )


def _pick(params: UsageViewParams, today: date) -> UsePick | Refusal:
    try:
        last = today if params.last is None else date.fromisoformat(params.last)
        first = (
            last - _WEEK if params.first is None else date.fromisoformat(params.first)
        )
    except (ValueError, OverflowError):
        return refusal("bad_request", "first, last: must be days such as 2026-12-01.")
    if first > last:
        return refusal("bad_request", "first: must not be after last.")
    return UsePick(first, last, params.keep or ())
