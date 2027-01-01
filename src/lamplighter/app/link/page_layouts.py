"""The capability `page_layouts`: pages the service waits for the app to lay out.

The app draws what an artifact's page looks like, so only it can say where
a text ends. The service lists what it waits for, the app is told through
the collection's mark, and answers with an act. An answer goes to a caller
that waits in this process and changes nothing in the store.

The failures the act expects: none. An answer nobody waits for any more is
no fault of the app's, so it is taken and dropped.
"""

import hashlib
from collections.abc import Mapping, Sequence

from lamplighter.app.link.act_runner import ActRow, Plan, Written
from lamplighter.app.link.context import LinkContext, MarkOf, ReadHandler
from lamplighter.core.page_layouts import PageLayouts
from lamplighter.ports import Failure
from lamplighter.ports.owner_records import (
    CollectionName,
    PageLayoutAnswerParams,
    PageLayoutAnswerReturns,
    PageLayoutWanted,
    PageLayoutWantedParams,
    PageLayoutWantedReturns,
    Rev,
)


async def page_layout_wanted(
    context: LinkContext, params: PageLayoutWantedParams
) -> PageLayoutWantedReturns | Failure:
    """Give the pages that wait now, the longest wait first."""
    del params
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    wanted = _wanted(context)
    return PageLayoutWantedReturns(wanted=wanted, rev=_mark(wanted), at_pos=at_pos)


async def page_layout_answer(
    context: LinkContext, params: PageLayoutAnswerParams, client: str
) -> Plan:
    """Plan to hand an answer to the caller that waits for it."""
    del client

    async def hand_over() -> object:
        context.own.get(PageLayouts).answer(params.layout, params.found)
        return PageLayoutAnswerReturns(at_pos=0)

    return Plan(Written(hand_over), state="")


def _wanted(context: LinkContext) -> tuple[PageLayoutWanted, ...]:
    # The read-only reader has no service that could wait, and no parts.
    parts = context.own.find(PageLayouts)
    return tuple(
        PageLayoutWanted(
            id=each.layout_id,
            artifact=each.artifact_id,
            version=each.version,
            tab=each.tab,
        )
        for each in (() if parts is None else parts.wanted())
    )


def _mark(wanted: Sequence[PageLayoutWanted]) -> Rev:
    # Each wait has an id of its own, so the ids alone say what the list is.
    ids = " ".join(each.id for each in wanted)
    return hashlib.sha256(ids.encode("utf-8")).hexdigest()


async def _page_layouts_rev(context: LinkContext) -> Rev | Failure:
    return _mark(_wanted(context))


READS: Mapping[str, ReadHandler] = {"page_layout.wanted": page_layout_wanted}

ACTS: Mapping[str, ActRow] = {"page_layout.answer": ActRow(handler=page_layout_answer)}

MARKS: Mapping[CollectionName, MarkOf] = {"page_layouts": _page_layouts_rev}
