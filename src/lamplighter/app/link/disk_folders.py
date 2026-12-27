"""The capability `disk_folders`: the folders of this Mac you opened, and closing one.

A folder is opened only by your yes to a question that asks for it (see
`question_answer.py`), so there is no act here that opens one.

The failures each act expects: none from its store. A path that names no
open folder is refused with `no_such` before anything is saved.
"""

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass

from lamplighter.app.link.act_runner import ActRow, Plan, Saved
from lamplighter.app.link.context import LinkContext, MarkOf, ReadHandler
from lamplighter.ports import (
    ActChange,
    DiskFolderStore,
    Failure,
    canonical_json,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import CollectionName, Rev

_NOT_OPEN = "That folder is not open. Nothing changed."


@dataclass(frozen=True)
class DiskFolderParts:
    """What the handlers read: the folders you opened."""

    store: DiskFolderStore


async def disk_folder_list(
    context: LinkContext, params: records.DiskFolderListParams
) -> records.DiskFolderListReturns | Failure:
    """Give every folder you opened, by its path."""
    del params
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    shown = await _shown(context)
    if isinstance(shown, Failure):
        return shown
    return records.DiskFolderListReturns(folders=shown, rev=_mark(shown), at_pos=at_pos)


async def disk_folder_close(
    context: LinkContext, params: records.DiskFolderCloseParams, client: str
) -> Plan | Refusal | Failure:
    """Plan the end of a folder's being open."""
    del client
    shown = await _shown(context)
    if isinstance(shown, Failure):
        return shown
    if params.path not in [each.path for each in shown]:
        return refusal("no_such", _NOT_OPEN)
    change = ActChange(close_on_disk=(params.path,))
    return Plan(Saved(change, records.DiskFolderCloseReturns(at_pos=0)), state="")


async def _rev(context: LinkContext) -> Rev | Failure:
    shown = await _shown(context)
    return shown if isinstance(shown, Failure) else _mark(shown)


async def _shown(context: LinkContext) -> tuple[records.DiskFolder, ...] | Failure:
    # A link with no such parts, as a test builds one, has no open folders.
    parts = context.own.find(DiskFolderParts)
    rows = () if parts is None else await parts.store.all()
    if isinstance(rows, Failure):
        return rows
    return tuple(
        records.DiskFolder(path=row.path, access=row.access, opened_at=row.opened_at)
        for row in rows
    )


def _mark(shown: tuple[records.DiskFolder, ...]) -> Rev:
    kept = [[each.path, each.access, each.opened_at] for each in shown]
    return hashlib.sha256(canonical_json(kept).encode("utf-8")).hexdigest()


READS: Mapping[str, ReadHandler] = {"disk_folder.list": disk_folder_list}
ACTS: Mapping[str, ActRow] = {
    "disk_folder.close": ActRow(handler=disk_folder_close),
}
MARKS: Mapping[CollectionName, MarkOf] = {"disk_folders": _rev}
