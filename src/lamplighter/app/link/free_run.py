"""Whether the run you are about to start begins on a model on this Mac, for free.

A day's money limit that is used up stops only calls that cost money, so
what you send to such a run is not refused for it.
"""

from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.kept_here import starts_here
from lamplighter.ports import Failure


async def begins_free(
    context: LinkContext, kept_here: bool, own_model: str | None
) -> bool | Failure:
    """Say whether the run's first call goes to a model on this Mac.

    It does in a run kept on this Mac, and in any run while you keep all work on this
    Mac. Any other run begins on `own_model`, the one you set for its chat,
    or else on your main model.
    """
    if kept_here or context.settings.held.get().keep_here:
        return True
    return await starts_here(context, own_model)
