"""Makes and changes artifacts in the store's SQLite file."""

import hashlib
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from lamplighter.adapters.sqlite.artifact_comments import add_comment_line
from lamplighter.adapters.sqlite.artifact_edits import (
    SOURCE,
    Editing,
    clash,
    edit_part,
    refused,
)
from lamplighter.adapters.sqlite.artifact_going_back import (
    go_back,
    go_back_layout,
    take_back,
)
from lamplighter.adapters.sqlite.artifact_look_ups import keep_look_ups
from lamplighter.adapters.sqlite.artifact_marks import (
    Kept,
    Marks,
    kept_artifact,
    leave_marks,
    unknown_artifact,
)
from lamplighter.adapters.sqlite.artifact_rows import PartRows
from lamplighter.adapters.sqlite.artifact_words import hide_title, show_title
from lamplighter.adapters.sqlite.change_store import insert_changes
from lamplighter.adapters.sqlite.errors import damaged
from lamplighter.adapters.sqlite.file_log import clear_log
from lamplighter.adapters.sqlite.link_store import set_links
from lamplighter.adapters.sqlite.transaction import Body, write
from lamplighter.ports import (
    AddPart,
    ArtifactChange,
    ArtifactEdit,
    Asker,
    ByRun,
    ChangedBy,
    ChangeWord,
    Clock,
    Failure,
    GoBack,
    GoBackLayout,
    JsonObject,
    LinksSet,
    NewArtifact,
    SavedVersion,
    SetLook,
    SetTitle,
    TakeBack,
    ThingChange,
    ThingName,
    by_problem,
    check_artifact_change,
    check_new_artifact,
    is_artifact_id,
    may_know,
    saved_json,
    to_plain,
    utc_text,
)

# The change id of the save that makes an artifact. No caller can give an
# empty one, so it is never taken for another change.
_MADE = ""

# What an artifact held, removed when it is emptied. The comments' lines go
# first, since they are found by their comments.
_HELD = (
    "DELETE FROM artifact_comment_lines WHERE comment_id IN"
    " (SELECT comment_id FROM artifact_comments WHERE artifact_id = ?)",
    "DELETE FROM artifact_comments WHERE artifact_id = ?",
    "DELETE FROM artifact_sends WHERE artifact_id = ?",
    "DELETE FROM artifact_layouts WHERE artifact_id = ?",
    "DELETE FROM artifact_contents WHERE artifact_id = ?",
    "DELETE FROM artifact_looks WHERE artifact_id = ?",
    "DELETE FROM artifact_look_ups WHERE artifact_id = ?",
    "DELETE FROM artifact_saves WHERE artifact_id = ?",
    "DELETE FROM links WHERE from_kind = 'artifact' AND from_id = ?",
)


@dataclass(slots=True)
class _Save:
    """One save under way: what it edits, and the title and look it leaves."""

    editing: Editing
    kept: Kept
    title: str
    look: str


@dataclass(frozen=True, slots=True)
class _Whole:
    artifact_id: str
    artifact_no: int
    title: str
    deleted: bool
    emptied: bool


class SqliteArtifactStore:
    """Writes the artifacts' tables, each save in one transaction. Satisfies
    ArtifactStore."""

    def __init__(
        self, connection: sqlite3.Connection, clock: Clock, max_record_bytes: int
    ) -> None:
        """Write through `connection`; `clock` says when each version was made."""
        self._connection = connection
        self._clock = clock
        self._max_record_bytes = max_record_bytes

    async def make(self, new: NewArtifact) -> SavedVersion | Failure:
        """Save a new artifact at version 1."""
        wrong = check_new_artifact(new, self._max_record_bytes, SOURCE)
        if wrong is not None:
            return wrong
        at = utc_text(self._clock.now())
        most = self._max_record_bytes
        return self._write(lambda c: _make(c, new, most, at))

    async def save(self, change: ArtifactChange) -> SavedVersion | Failure:
        """Save the edits as the next version."""
        wrong = check_artifact_change(change, self._max_record_bytes, SOURCE)
        if wrong is not None:
            return wrong
        at = utc_text(self._clock.now())
        most = self._max_record_bytes
        return self._write(lambda c: _save(c, change, most, at))

    async def delete(
        self, artifact_id: str, by: ChangedBy, asker: Asker
    ) -> None | Failure:
        """Take the artifact away, so that it can still be brought back."""
        return self._change_whole(artifact_id, asker, by, _delete)

    async def bring_back(
        self, artifact_id: str, by: ChangedBy, asker: Asker
    ) -> None | Failure:
        """Give a deleted artifact back as it was."""
        return self._change_whole(artifact_id, asker, by, _bring_back)

    async def empty(self, artifact_id: str, by: ChangedBy) -> None | Failure:
        """Remove for good what a deleted artifact held, from the file too."""
        emptied = self._change_whole(artifact_id, "you", by, _empty)
        if emptied is None:
            clear_log(self._connection)
        return emptied

    def _change_whole(
        self,
        artifact_id: str,
        asker: Asker,
        by: ChangedBy,
        change: Callable[[sqlite3.Connection, _Whole, ChangedBy, str], None | Failure],
    ) -> None | Failure:
        if not is_artifact_id(artifact_id):
            return unknown_artifact(artifact_id, SOURCE)
        problem = by_problem(by)
        if problem is not None:
            return refused(problem)
        at = utc_text(self._clock.now())

        def body(c: sqlite3.Connection) -> None | Failure:
            row = c.execute(
                "SELECT artifact_no, title, kept_here, deleted_at, emptied_at"
                " FROM artifacts WHERE artifact_id = ?",
                (artifact_id,),
            ).fetchone()
            if row is None or not may_know(asker, bool(row[2])):
                return unknown_artifact(artifact_id, SOURCE)
            whole = _Whole(
                artifact_id, row[0], row[1], row[3] is not None, row[4] is not None
            )
            return change(c, whole, by, at)

        return self._write(body)

    def _write[T](self, body: Body[T]) -> T | Failure:
        # What the caller gave was checked before, so a value that does not
        # fit here was read from a row that is damaged.
        try:
            return write(self._connection, SOURCE, body)
        except ValueError:
            return damaged("An artifact's row does not fit its record.", SOURCE)


def _make(
    c: sqlite3.Connection, new: NewArtifact, max_record_bytes: int, at: str
) -> SavedVersion | Failure:
    made_hash = _hash_of(new, new.parts)
    used = c.execute(
        "SELECT kept_here FROM artifacts WHERE artifact_id = ?", (new.artifact_id,)
    ).fetchone()
    if used is not None:
        # The words are the same whatever the id was used for, so an ordinary
        # run learns no more than that it is used.
        seen = None
        if may_know(new.asker, bool(used[0])):
            seen = _seen_before(c, new.artifact_id, _MADE, made_hash)
        return seen or _same_change()
    marks = _marks_made_with(c, new)
    if isinstance(marks, Failure):
        return marks
    artifact_no = c.execute(
        "INSERT INTO artifacts (artifact_id, type, title, kept_here, outside, version,"
        " made_at, changed_at, v) VALUES (?, ?, ?, ?, ?, 1, ?, ?, 1)"
        " RETURNING artifact_no",
        (
            new.artifact_id,
            new.type,
            new.title,
            marks.kept_here,
            marks.outside,
            at,
            at,
        ),
    ).fetchone()[0]
    show_title(c, artifact_no, new.title)
    _write_look(c, new.artifact_id, 1, saved_json(new.look))
    editing = _editing(PartRows(c, new.artifact_id, 1), new.parts, max_record_bytes)
    for part in new.parts:
        wrong = edit_part(editing, part)
        if wrong is not None:
            return wrong
    wrong = editing.finish()
    if wrong is not None:
        return wrong
    _remember(c, new.artifact_id, _MADE, made_hash, 1, True, True, new.line)
    _link_origin(c, new, at)
    after: JsonObject = {"title": new.title, "type": new.type}
    _note(c, new.artifact_id, "made", 1, at, new.by, None, after)
    return _answer(c, new.artifact_id, 1, made_version=True, title=True)


def _marks_made_with(c: sqlite3.Connection, new: NewArtifact) -> Marks | Failure:
    # What is made from a kept artifact can hold its words, so it has the
    # marks of all it was made from.
    marks = Marks(new.asker == "kept_run", new.outside)
    for source in new.made_from:
        if source.kind != "artifact":
            continue
        row = c.execute(
            "SELECT kept_here, outside FROM artifacts WHERE artifact_id = ?",
            (source.id,),
        ).fetchone()
        if row is None or not may_know(new.asker, bool(row[0])):
            return unknown_artifact(source.id, SOURCE)
        marks = Marks(marks.kept_here or bool(row[0]), marks.outside or bool(row[1]))
    return marks


def _link_origin(c: sqlite3.Connection, new: NewArtifact, at: str) -> None:
    name = ThingName("artifact", new.artifact_id)
    if isinstance(new.by, ByRun):
        chat = ThingName("chat", new.by.session_id)
        set_links(c, LinksSet(name, "made_in", (chat,), at))
    if new.made_from:
        set_links(c, LinksSet(name, "made_from", new.made_from, at))


def _save(
    c: sqlite3.Connection, change: ArtifactChange, max_record_bytes: int, at: str
) -> SavedVersion | Failure:
    artifact_id = change.artifact_id
    kept = kept_artifact(c, artifact_id, change.asker, SOURCE)
    if isinstance(kept, Failure):
        return kept
    change_hash = _hash_of(change, change.edits)
    seen = _seen_before(c, artifact_id, change.change_id, change_hash)
    if seen is not None:
        return seen
    rows = PartRows(c, artifact_id, kept.version + 1)
    editing = _editing(rows, change.edits, max_record_bytes)
    save = _Save(editing, kept, kept.title, _look_at(c, artifact_id, kept.version))
    for edit in change.edits:
        wrong = _edit(c, save, edit)
        if wrong is not None:
            return wrong
    wrong = editing.finish()
    if wrong is not None:
        return wrong
    marks = leave_marks(c, kept, change.asker, change.outside)
    version = _keep_version(c, change, save, at)
    _note_save(c, change, save, version, marks, at)
    made_version = version > kept.version
    title = save.title != kept.title
    _remember(
        c,
        artifact_id,
        change.change_id,
        change_hash,
        version,
        made_version,
        title,
        change.line,
    )
    keep_look_ups(c, artifact_id, change.look_ups)
    if change.comment_line is not None:
        landed_in = version if made_version else None
        wrong = add_comment_line(
            c, artifact_id, change.comment_line, change.by, landed_in, at
        )
        if wrong is not None:
            return wrong
    return _answer(c, artifact_id, version, made_version=made_version, title=title)


def _editing(
    rows: PartRows, edits: Sequence[ArtifactEdit], max_record_bytes: int
) -> Editing:
    # Counted from the last edit to the first, so all that follow a part are
    # counted before the part itself.
    followers: dict[str, int] = {}
    for edit in reversed(edits):
        if isinstance(edit, AddPart):
            and_this = 1 + followers.get(edit.part_id, 0)
            followers[edit.after] = max(and_this, followers.get(edit.after, 0))
    return Editing(rows, max_record_bytes, followers=followers)


def _edit(c: sqlite3.Connection, save: _Save, edit: ArtifactEdit) -> Failure | None:
    if isinstance(edit, SetTitle):
        if edit.before != save.title:
            return clash([])
        save.title = edit.title
        return None
    now = save.kept.version
    if isinstance(edit, AddPart):
        return edit_part(save.editing, edit)
    if not 1 <= edit.read_at <= now:
        return refused(f"The artifact has no version {edit.read_at}.")
    match edit:
        case SetLook():
            return _change_look(c, save, saved_json(edit.look), edit.read_at)
        case GoBack() | GoBackLayout():
            return _go_back(c, save, edit)
        case TakeBack():
            wrong = _take_back_look(c, save, edit)
            return wrong or take_back(save.editing, edit.version, edit.read_at)
        case _:
            return edit_part(save.editing, edit)


def _go_back(
    c: sqlite3.Connection, save: _Save, edit: GoBack | GoBackLayout
) -> Failure | None:
    if edit.to > save.kept.version:
        return refused(f"The artifact has no version {edit.to}.")
    look = _look_at(c, save.editing.rows.artifact_id, edit.to)
    wrong = _change_look(c, save, look, edit.read_at)
    if wrong is not None:
        return wrong
    go = go_back if isinstance(edit, GoBack) else go_back_layout
    return go(save.editing, edit.to, edit.read_at)


def _change_look(
    c: sqlite3.Connection, save: _Save, look: str, read_at: int
) -> Failure | None:
    if look == save.look:
        return None
    changed_at = c.execute(
        "SELECT max(since) FROM artifact_looks WHERE artifact_id = ?",
        (save.editing.rows.artifact_id,),
    ).fetchone()[0]
    if changed_at > read_at:
        return clash([])
    save.look = look
    return None


def _take_back_look(
    c: sqlite3.Connection, save: _Save, edit: TakeBack
) -> Failure | None:
    artifact_id = save.editing.rows.artifact_id
    before = _look_at(c, artifact_id, edit.version - 1)
    if before == _look_at(c, artifact_id, edit.version):
        return None
    return _change_look(c, save, before, edit.read_at)


def _look_at(c: sqlite3.Connection, artifact_id: str, version: int) -> str:
    row = c.execute(
        "SELECT look FROM artifact_looks WHERE artifact_id = ? AND since <= ?"
        " AND (until IS NULL OR until > ?)",
        (artifact_id, version, version),
    ).fetchone()
    if row is None:
        raise ValueError(f"the artifact has no look at version {version}")
    return row[0]


def _write_look(
    c: sqlite3.Connection, artifact_id: str, version: int, look: str
) -> None:
    c.execute(
        "UPDATE artifact_looks SET until = ? WHERE artifact_id = ? AND until IS NULL",
        (version, artifact_id),
    )
    c.execute(
        "INSERT INTO artifact_looks (artifact_id, since, look) VALUES (?, ?, ?)",
        (artifact_id, version, look),
    )


def _keep_version(
    c: sqlite3.Connection, change: ArtifactChange, save: _Save, at: str
) -> int:
    # Gives the version after the save: the one before when nothing changed.
    kept, rows = save.kept, save.editing.rows
    look_changed = save.look != _look_at(c, change.artifact_id, kept.version)
    title_changed = save.title != kept.title
    if not (look_changed or title_changed or rows.changed_in(rows.version)):
        return kept.version
    if look_changed:
        _write_look(c, change.artifact_id, rows.version, save.look)
    if title_changed:
        hide_title(c, kept.artifact_no, kept.title)
        show_title(c, kept.artifact_no, save.title)
    c.execute(
        "UPDATE artifacts SET version = ?, title = ?, changed_at = ?"
        " WHERE artifact_no = ?",
        (rows.version, save.title, at, kept.artifact_no),
    )
    return rows.version


def _note_save(
    c: sqlite3.Connection,
    change: ArtifactChange,
    save: _Save,
    version: int,
    marks: Marks,
    at: str,
) -> None:
    before: JsonObject = {}
    after: JsonObject = {}
    if save.title != save.kept.title:
        before, after = {"title": save.kept.title}, {"title": save.title}
    if marks.kept_here:
        before, after = {**before, "kept_here": False}, {**after, "kept_here": True}
    if marks.outside:
        before, after = {**before, "outside": False}, {**after, "outside": True}
    if version > save.kept.version:
        after = {**after, **_went_back(change.edits)}
    if version > save.kept.version or after:
        _note(
            c,
            change.artifact_id,
            "changed",
            version,
            at,
            change.by,
            before or None,
            after or None,
        )


def _went_back(edits: Sequence[ArtifactEdit]) -> JsonObject:
    # What Earlier versions says of a version that wrote nothing new.
    for edit in edits:
        if isinstance(edit, GoBack | GoBackLayout):
            return {"back_to": edit.to}
        if isinstance(edit, TakeBack):
            return {"undid": True}
    return {}


def _note(
    c: sqlite3.Connection,
    artifact_id: str,
    what: ChangeWord,
    version: int | None,
    at: str,
    by: ChangedBy,
    before: JsonObject | None = None,
    after: JsonObject | None = None,
) -> None:
    thing = ThingName("artifact", artifact_id, at=version)
    insert_changes(c, (ThingChange(thing, what, at, by, before, after),))


def _remember(
    c: sqlite3.Connection,
    artifact_id: str,
    change_id: str,
    change_hash: str,
    version: int,
    made_version: bool,
    title_changed: bool,
    line: str,
) -> None:
    c.execute(
        "INSERT INTO artifact_saves (artifact_id, change_id, change_hash, version,"
        " made_version, title_changed, line) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            artifact_id,
            change_id,
            change_hash,
            version,
            made_version,
            title_changed,
            line,
        ),
    )


def _seen_before(
    c: sqlite3.Connection, artifact_id: str, change_id: str, change_hash: str
) -> SavedVersion | Failure | None:
    row = c.execute(
        "SELECT change_hash, version, made_version, title_changed FROM artifact_saves"
        " WHERE artifact_id = ? AND change_id = ?",
        (artifact_id, change_id),
    ).fetchone()
    if row is None:
        return None
    saved_hash, version, made_version, title = row
    if saved_hash != change_hash:
        return _same_change()
    return _answer(
        c, artifact_id, version, made_version=bool(made_version), title=bool(title)
    )


def _same_change() -> Failure:
    return Failure(
        kind="conflict",
        effect="none",
        message="The id was used before, for something else.",
        source=SOURCE,
        detail={"check": "same_change"},
    )


def _answer(
    c: sqlite3.Connection,
    artifact_id: str,
    version: int,
    *,
    made_version: bool,
    title: bool,
) -> SavedVersion:
    # Read back from the rows, so a repeat gives the same answer as the
    # first save, whatever was saved in between.
    if not made_version:
        return SavedVersion(version, (), title=False, look=False)
    look = c.execute(
        "SELECT 1 FROM artifact_looks WHERE artifact_id = ? AND since = ?",
        (artifact_id, version),
    ).fetchone()
    parts = PartRows(c, artifact_id, version).changed_in(version)
    return SavedVersion(version, parts, title=title, look=look is not None)


def _hash_of(record: NewArtifact | ArtifactChange, edits: Sequence[object]) -> str:
    # Two edits with the same fields can do different things, so each is
    # hashed with the name of what it does.
    names = [type(edit).__name__ for edit in edits]
    text = saved_json({"edits": names, "record": to_plain(record)})
    return hashlib.sha256(text.encode()).hexdigest()


def _delete(
    c: sqlite3.Connection, whole: _Whole, by: ChangedBy, at: str
) -> None | Failure:
    if whole.deleted:
        return None
    _hide_all(c, whole)
    c.execute(
        "UPDATE artifacts SET deleted_at = ? WHERE artifact_no = ?",
        (at, whole.artifact_no),
    )
    _note(c, whole.artifact_id, "deleted", None, at, by)
    return None


def _bring_back(
    c: sqlite3.Connection, whole: _Whole, by: ChangedBy, at: str
) -> None | Failure:
    if whole.emptied:
        return refused(f"The artifact {whole.artifact_id} is gone for good.")
    if not whole.deleted:
        return None
    c.execute(
        "UPDATE artifacts SET deleted_at = NULL WHERE artifact_no = ?",
        (whole.artifact_no,),
    )
    show_title(c, whole.artifact_no, whole.title)
    c.execute(
        "INSERT INTO artifact_words (rowid, words) SELECT contents_id, words"
        " FROM artifact_contents WHERE artifact_id = ? AND until IS NULL",
        (whole.artifact_id,),
    )
    _note(c, whole.artifact_id, "brought_back", None, at, by)
    return None


def _hide_all(c: sqlite3.Connection, whole: _Whole) -> None:
    hide_title(c, whole.artifact_no, whole.title)
    c.execute(
        "INSERT INTO artifact_words (artifact_words, rowid, words)"
        " SELECT 'delete', contents_id, words FROM artifact_contents"
        " WHERE artifact_id = ? AND until IS NULL",
        (whole.artifact_id,),
    )


def _empty(
    c: sqlite3.Connection, whole: _Whole, by: ChangedBy, at: str
) -> None | Failure:
    if whole.emptied:
        return None
    if not whole.deleted:
        return refused(f"The artifact {whole.artifact_id} is not deleted.")
    for statement in _HELD:
        c.execute(statement, (whole.artifact_id,))
    c.execute(
        "UPDATE artifacts SET title = '', emptied_at = ? WHERE artifact_no = ?",
        (at, whole.artifact_no),
    )
    _note(c, whole.artifact_id, "emptied", None, at, by)
    return None
