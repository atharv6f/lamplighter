"""Whether the run you are about to start begins on a model on this Mac, for free.

A day's money limit that is used up stops only calls that cost money, so
what you send to such a run is not refused for it.
"""

from lamplighter.app.chosen_routes import models_in_use
from lamplighter.app.draft_in_use import version_now
from lamplighter.app.link.configs import version_stores
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.models import entries_of, names_here, routes_of
from lamplighter.ports import Failure


async def begins_free(
    context: LinkContext, private: bool, own_model: str | None
) -> bool | Failure:
    """Say whether the run's first call goes to a model on this Mac.

    It does in a private run, and in any run while you keep all work on this
    Mac. Any other run begins on `own_model`, the one you set for its chat,
    or else on your main model.
    """
    if private or context.settings.held.get().keep_here:
        return True
    now = await version_now(version_stores(context))
    if isinstance(now, Failure):
        return now
    entries = entries_of(now.active)
    named = own_model in {entry.name for entry in entries}
    first = own_model if named else models_in_use(routes_of(now.active)).get("main")
    return first in names_here(entries)
