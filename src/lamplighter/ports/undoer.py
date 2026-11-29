"""The undo port: change sets from recipes, the folder now, and paths put back."""

from dataclasses import dataclass
from typing import Literal, Protocol

from lamplighter.ports.blob_store import BlobHandle
from lamplighter.ports.effect_ledger import Effect
from lamplighter.ports.failure import Failure

type EntryKind = Literal["dir", "file", "link", "other"]

type PutBackOutcome = Literal["already", "done", "changed_since", "failed"]

# The owner's read, write and search bits, which an undo adds to a folder
# before it writes in it, and takes off again last.
OWNER_BITS = 0o700


@dataclass(frozen=True, slots=True)
class Entry:
    """What one path in the work folder is: a folder, a file, a link or other.

    `mode` is a folder's or a file's permission bits. A file a file tool
    changed has none, since its recipe keeps no mode. `hash` is a file's
    check hash, the one the file tools use. `to` is a link's text. `blob`
    is where a file's bytes are kept, on the side an undo puts back, or
    None when no copy was kept.
    """

    kind: EntryKind
    mode: int | None = None
    hash: str | None = None
    to: str | None = None
    blob: BlobHandle | None = None


@dataclass(frozen=True, slots=True)
class PathChange:
    """One path an effect changed: what it was before, and what it became."""

    path: str
    before: Entry | None
    after: Entry | None


@dataclass(frozen=True, slots=True)
class ChangeSet:
    """What undoing one effect would put back, or the one reason it cannot.

    With a reason, `changes` is empty. The changes are in path order.
    """

    changes: tuple[PathChange, ...] = ()
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class PutBack:
    """How putting one path back ended, and why when it failed."""

    outcome: PutBackOutcome
    why: str | None = None


def entries_match(one: Entry | None, other: Entry | None) -> bool:
    """Say whether two entries are the same thing, as the plan of an undo sees it.

    Two entries match when both are none, or their kinds are equal and: for
    a folder, the modes are equal; for a file, the hashes are equal, and the
    modes are equal when both have one; for a link, the texts are equal. An
    `other` entry matches nothing, so an undo never touches one.
    """
    if one is None or other is None:
        return one is None and other is None
    if one.kind != other.kind:
        return False
    match one.kind:
        case "dir":
            return one.mode == other.mode
        case "file":
            modes_agree = (
                one.mode is None or other.mode is None or one.mode == other.mode
            )
            return one.hash == other.hash and modes_agree
        case "link":
            return one.to == other.to
        case "other":
            return False


def now_matches(now: Entry | None, side: Entry | None) -> bool:
    """Say whether a path as it is now is a side of a change.

    As `entries_match`, but a folder also matches a side whose mode is its
    own without the owner's bits: an undo cut off after it added them, and
    before it set the folder's last mode, is carried on, not called changed.
    """
    if entries_match(now, side):
        return True
    return (
        now is not None
        and side is not None
        and now.kind == side.kind == "dir"
        and side.mode is not None
        and now.mode == side.mode | OWNER_BITS
    )


def on_the_way(now: Entry | None, after: Entry | None, before: Entry | None) -> bool:
    """Say whether a path as it is now is a side of its change, or between the two.

    As `now_matches` for either side. Putting back a path whose kind
    changes takes two writes, the old entry removed and the new one made,
    and a folder is made with the owner's bits only and given its mode
    after. So a kill between them leaves nothing there, or a folder with no
    bit beyond the owner's, and the next put back carries on from it.
    """
    if now_matches(now, after) or now_matches(now, before):
        return True
    if before is None or (after is not None and after.kind == before.kind):
        return False
    if now is None:
        return True
    return (
        before.kind == now.kind == "dir"
        and now.mode is not None
        and now.mode & ~OWNER_BITS == 0
    )


class Undoer(Protocol):
    """Reads undo recipes into change sets, reads the folder, and puts paths back.

    It works in one work folder, whose handle it holds. Callers can rely on
    this:

    - `changes`, `now` and `entry_of` only read, and never follow a link.
    - `changes` gives a reason, never a change, for an effect whose recipe
      names another work folder, or that changed a path with a part named
      `.git`.
    - `put_back` changes at most the one path, and only when it is now its
      `after` side or on the way to its `before` side, as `on_the_way`
      judges. It never writes outside the work folder or in a path with a
      part named `.git`, and reaches every path through the folder's handle
      without following a link. It gives `already`, and changes nothing,
      only when the path is its `before` side as `entries_match` judges, so
      a folder with the owner's bits added still gets its own mode back.
    - An expected failure is returned, never raised.
    """

    async def changes(self, effect: Effect) -> ChangeSet | Failure:
        """Give the paths undoing the effect would put back, or why it cannot."""
        ...

    async def now(self) -> dict[str, Entry] | Failure:
        """Give every entry of the work folder now, by its path, hashes only."""
        ...

    async def entry_of(self, path: str) -> Entry | None:
        """Give the path's entry now, hash and all, or None when nothing is there.

        A path the system will not let it read is `other`, which matches
        no side, so a caller never takes it for one.
        """
        ...

    async def put_back(
        self, path: str, after: Entry | None, before: Entry | None
    ) -> PutBack | Failure:
        """Make the path its `before` side, when it is now its `after` side."""
        ...
