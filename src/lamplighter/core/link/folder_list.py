"""Your folders of chats as a client sees them, each with its count, and their mark."""

import hashlib
from collections import Counter
from collections.abc import Mapping, Sequence

from lamplighter.ports import FolderRow, canonical_json
from lamplighter.ports import owner_records as records


def folders_shown(
    rows: Sequence[FolderRow], filed: Mapping[str, str]
) -> tuple[records.Folder, ...]:
    """Give each folder, in the order given, with how many sessions are filed in it.

    `filed` is each filed session's folder. A session filed in a folder that
    is gone counts nowhere.
    """
    counts = Counter(filed.values())
    return tuple(
        records.Folder(id=row.folder_id, name=row.name, sessions=counts[row.folder_id])
        for row in rows
    )


def folders_mark(shown: Sequence[records.Folder]) -> str:
    """Give the mark of the `folders` collection, which moves with any name or count.

    The counts are in it, so a session filed or taken out moves it and a
    client that shows the counts is told.
    """
    kept = [[folder.id, folder.name, folder.sessions] for folder in shown]
    return hashlib.sha256(canonical_json(kept).encode("utf-8")).hexdigest()
