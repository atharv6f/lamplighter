"""`run.change`: one action's changes path by path, from its undo recipe."""

from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.run_record_parts import RunRecordParts
from lamplighter.core.link import marked
from lamplighter.ports import Entry, Failure
from lamplighter.ports import PathChange as FolderChange
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal

_NO_ACTION = "No action has that id."
_NO_FOLDER = "The work folder cannot be opened now, so its changes are not known."


async def run_change(
    context: LinkContext, params: records.RunChangeParams
) -> records.RunChangeReturns | Refusal | Failure:
    """Give each path the action changed, what it was and what it became.

    The paths come from the action's undo recipe, the one record of them.
    When the recipe cannot give them, `why_not` says why and no path is
    given. A file's contents are named by their blob when a copy was kept.
    """
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    parts = context.own.get(RunRecordParts)
    effect = await parts.effects.effect(params.effect)
    if isinstance(effect, Failure):
        return effect
    if effect is None:
        return refusal("no_such", _NO_ACTION)
    if parts.undoer is None:
        return _none_shown(_NO_FOLDER, head)
    found = await parts.undoer.changes(effect)
    if isinstance(found, Failure):
        return found
    if found.reason is not None:
        return _none_shown(found.reason, head)
    paths = tuple(_path_change(change) for change in found.changes)
    return records.RunChangeReturns(paths=paths, at_pos=head)


def _none_shown(why: str, head: int) -> records.RunChangeReturns:
    # The service wrote the reason, so it is the harness's words.
    return records.RunChangeReturns(
        paths=(), why_not=marked(why, "harness"), at_pos=head
    )


def _path_change(change: FolderChange) -> records.PathChange:
    return records.PathChange(
        path=change.path,
        before=_state(change.before),
        after=_state(change.after),
    )


def _state(entry: Entry | None) -> records.PathState | None:
    if entry is None:
        return None
    body = (
        None
        if entry.blob is None
        else records.BlobRef(id=entry.blob.sha256, bytes=entry.blob.size)
    )
    return records.PathState(
        path_kind=entry.kind, hash=entry.hash, body=body, to=entry.to
    )
