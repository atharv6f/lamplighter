"""One path an action changed, as the link gives it: what it was and what it became."""

from lamplighter.ports import Entry
from lamplighter.ports import PathChange as FolderChange
from lamplighter.ports import owner_records as records


def path_change(change: FolderChange) -> records.PathChange:
    """Give one path's change, its contents named by blob where a copy was kept."""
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
