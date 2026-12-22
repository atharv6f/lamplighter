"""`copy.discard`: a copy goes, as you were shown it, with no turn going on.

The runner holds both lanes from this plan to the discard, as the act's
row says, so no turn works in the copy, or takes it, between the checks
here and the copy going.
"""

from dataclasses import replace
from functools import partial

from lamplighter.app.copy_info import info_of
from lamplighter.app.link.act_runner import Plan, Written
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.link_coding import Copies, LinkCoding
from lamplighter.ports import Failure, Workspace, is_id
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal

NAME_DIFFERS = "The name you typed is not the copy's name, so nothing was discarded."
NO_COPY = "No copy has that id."
DISCARDED = "The copy is discarded already."
UNFINISHED = (
    "A stop cut the copy's making off, so there is no copy to discard. The"
    " folders it left go when its session's copy is made again."
)
HOLDERS_UNKNOWN = (
    "The service is still reading which runs hold the copies. Try again in a moment."
)
HELD = (
    "The open run of session {session} works in the copy. Discard it once that"
    " run ends."
)
SAVED_SINCE = (
    "The copy was saved again since you were shown it, so nothing was discarded."
    " Read its change again."
)
NOT_READ = "The copy could not be read: {message}"
NOT_DISCARDED = "The copy was not wholly discarded: {message}"


async def copy_discard(
    context: LinkContext, params: records.CopyDiscardParams, client: str
) -> Plan | Refusal:
    """Plan the discard of the copy you were shown, once the checks pass.

    Checked first: the name you typed, that no open run holds the copy,
    that it is there, made and not discarded, and that its newest save is the
    one you were shown. A repeat after a stop finds the copy discarded and
    is refused with `no_such`; a discard a stop cut off is finished by the
    service's next start, which discards every discarded copy again.
    """
    del client
    if params.name_typed != params.workspace:
        return refusal("name_differs", NAME_DIFFERS)
    copies = context.own.get(LinkCoding).copies()
    if copies is None or not is_id(params.workspace):
        return refusal("no_such", NO_COPY)
    refused = await _not_to_discard(context, copies, params)
    if refused is not None:
        return refused
    write = partial(_discarded, copies.workspace, params.workspace)
    return Plan(Written(write), state="")


async def _not_to_discard(
    context: LinkContext, copies: Copies, params: records.CopyDiscardParams
) -> Refusal | None:
    # Why the copy is not to go now, or None.
    holders = context.own.get(LinkCoding).holders()
    if holders is None:
        return refusal("not_ready", HOLDERS_UNKNOWN)
    holder = holders.get(params.workspace)
    if holder is not None:
        return refusal("copy_held", HELD.format(session=holder))
    info = await info_of(copies.workspace, params.workspace)
    if isinstance(info, Failure):
        return refusal("not_ready", NOT_READ.format(message=info.message))
    if info is None:
        return refusal("no_such", NO_COPY)
    if info.state == "discarded":
        return refusal("no_such", DISCARDED)
    # It has no record, which a discard needs, and nothing a run saved.
    if info.state == "unfinished":
        return refusal("no_such", UNFINISHED)
    return await _saved_since(copies.workspace, info.workspace_id, params.commit)


async def _saved_since(
    workspace: Workspace, workspace_id: str, shown: str | None
) -> Refusal | None:
    # Whether the copy was saved since you were shown it. A save that did
    # not go through leaves no commit, so it reads as no save, as
    # `copy.changes` shows it with no commit.
    newest = await workspace.newest(workspace_id)
    if isinstance(newest, Failure):
        return refusal("not_ready", NOT_READ.format(message=newest.message))
    commit = None if newest is None else newest.commit
    return None if commit == shown else refusal("changed_since_shown", SAVED_SINCE)


async def _discarded(
    workspace: Workspace, workspace_id: str
) -> records.CopyDiscardReturns | Refusal:
    # The workspace says how far a discard that failed went: a copy taken
    # away while a process it left may still run is discarded all the same,
    # and the refusal says so with its effect. Either way, the next discard
    # of the copy, as each start of the service runs one, finishes it.
    failed = await workspace.discard(workspace_id)
    if failed is not None:
        said = refusal("not_ready", NOT_DISCARDED.format(message=failed.message))
        return replace(said, effect=failed.effect)
    return records.CopyDiscardReturns(at_pos=0)
