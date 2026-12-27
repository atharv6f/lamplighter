"""Random changes to an artifact, held against a plain picture of each version.

Each run makes a few hundred edits: some of what was read long ago, some
that go back. After each save the test compares the whole artifact, every
earlier version now and then, and the words a search looks in.
"""

import random
from collections.abc import Callable
from pathlib import Path

import pytest

from lamplighter.ports import (
    COLUMN,
    FIRST,
    LAST,
    ROW,
    AddPart,
    ArtifactAt,
    ArtifactPart,
    Failure,
    GoBack,
    GoBackLayout,
    JsonObject,
    MovePart,
    SavedVersion,
    SetLook,
    ShapePart,
    TakeBack,
    TakeOutPart,
    WriteCells,
    WritePart,
)
from tests.artifact_kit import PLAIN, WARM, World, open_world, part_id, text
from tests.plain_artifact import PlainEdit, PlainVersion, plain_of, same

SAVES = 120
WORDS = ("lemon", "bread", "river", "blanket", "Étienne", "7 pm", "bee")


class Changing:
    """One artifact under random changes, with a whole copy of each version."""

    def __init__(self, world: World, seed: int) -> None:
        self.world = world
        self.dice = random.Random(seed)
        self.used = 3
        world.make(
            text(1, "What to bring"),
            AddPart(part_id(2), "list", None, LAST),
            AddPart(part_id(3), COLUMN, part_id(2), LAST, name="Thing"),
        )
        self.copies = [world.now()]

    @property
    def version(self) -> int:
        return len(self.copies)

    def plain(self, version: int) -> PlainVersion:
        return plain_of(self.copies[version - 1])

    def parts(self, version: int) -> dict[str, ArtifactPart]:
        return {part.part_id: part for part in self.copies[version - 1].parts}

    def changed_since(self, part: str, version: int, *, layout: bool) -> bool:
        """Say whether a later version changed the part, from the copies alone."""
        for later in range(version + 1, self.version + 1):
            here = self.parts(later).get(part)
            if here is None:
                if part in self.parts(later - 1):
                    return True
            elif later == (here.layout_since if layout else here.contents_since):
                return True
        return False

    def saved(self, result: SavedVersion) -> ArtifactAt:
        """Keep a copy of the version a save made, and check what the save said."""
        now = self.world.now()
        assert now.version == result.version
        if result.version == self.version:
            assert (result.parts, result.look) == ((), False)
            assert now == self.copies[-1]
            return now
        assert result.version == self.version + 1
        self.copies.append(now)
        before, after = self.parts(self.version - 1), self.parts(self.version)
        assert result.parts == tuple(
            sorted(p for p in {*before, *after} if before.get(p) != after.get(p))
        )
        assert result.look == (self.copies[-2].look != now.look)
        return now


def _any_edit(changing: Changing, now: PlainVersion) -> PlainEdit:
    dice = changing.dice
    stale = dice.random() < 0.2
    read_at = dice.randint(1, changing.version) if stale else changing.version
    if len(now.parts) < 4 or dice.random() < 0.35:
        return _new_part(changing, now)
    part = dice.choice(sorted(now.parts))
    kind = now.parts[part].kind
    choice = dice.random()
    if choice < 0.45:
        if kind == ROW:
            cells = _cells(changing, now, now.parent(part))
            return WriteCells(part, read_at, cells)
        words = dice.choice(WORDS)
        return WritePart(part, read_at, {"md": words}, words)
    if choice < 0.75:
        parent, after = _spot(changing, now, kind, now.tree(part))
        return MovePart(part, read_at, parent, after)
    if choice < 0.88:
        return ShapePart(
            part, read_at, dice.choice(WORDS), {"wide": dice.random() < 0.5}
        )
    return TakeOutPart(part, read_at)


def _new_part(changing: Changing, now: PlainVersion) -> AddPart:
    dice = changing.dice
    kind = dice.choice(("text", "text", "list", COLUMN, COLUMN, ROW, ROW, ROW))
    parent, after = _spot(changing, now, kind, [])
    changing.used += 1
    words = dice.choice(WORDS)
    body: JsonObject = {"md": words}
    if kind == ROW:
        body = _cells(changing, now, parent)
    return AddPart(part_id(changing.used), kind, parent, after, body, words, words)


def _spot(
    changing: Changing, now: PlainVersion, kind: str, moving: list[str]
) -> tuple[str | None, str]:
    # Rows and columns go in lists. Anything else goes at the top or in a
    # list too, but never under the part that moves.
    dice = changing.dice
    lists = [p for p, part in now.parts.items() if part.kind == "list"]
    parents: list[str | None] = [p for p in sorted(lists) if p not in moving]
    if kind not in (ROW, COLUMN) or not parents:
        parents.append(None)
    parent = dice.choice(parents)
    return parent, dice.choice((FIRST, LAST, *now.under.get(parent, ())))


def _cells(changing: Changing, now: PlainVersion, parent: str | None) -> JsonObject:
    columns = [p for p in now.under.get(parent, ()) if now.parts[p].kind == COLUMN]
    values = (None, 1, 1.0, True, "bread", ["river", "bee"])
    return {
        column: changing.dice.choice(values)
        for column in columns
        if changing.dice.random() < 0.7
    }


def _is_stale(changing: Changing, edit: PlainEdit) -> bool:
    # Says whether the store must give a conflict, from the copies alone.
    now = changing.plain(changing.version)
    if isinstance(edit, AddPart) or edit.part_id not in now.parts:
        return False
    since = edit.read_at
    match edit:
        case WritePart():
            return changing.changed_since(edit.part_id, since, layout=False)
        case WriteCells():
            if not changing.changed_since(edit.part_id, since, layout=False):
                return False
            then = changing.plain(since).parts.get(edit.part_id)
            read: JsonObject = {} if then is None else then.body
            held = now.parts[edit.part_id].body
            return any(repr(read.get(c)) != repr(held.get(c)) for c in edit.cells)
        case MovePart():
            leaves = edit.parent != now.parent(edit.part_id)
            return changing.changed_since(edit.part_id, since, layout=True) or (
                leaves and _has_cells_since(changing, now, edit.part_id, since)
            )
        case ShapePart():
            return changing.changed_since(edit.part_id, since, layout=True)
        case TakeOutPart():
            return any(
                changing.changed_since(part, since, layout=layout)
                for part in now.tree(edit.part_id)
                for layout in (True, False)
            ) or _has_cells_since(changing, now, edit.part_id, since)


def _has_cells_since(
    changing: Changing, now: PlainVersion, column: str, since: int
) -> bool:
    if now.parts[column].kind != COLUMN:
        return False
    then = changing.plain(since).parts
    return any(
        now.parts[row].kind == ROW
        and changing.changed_since(row, since, layout=False)
        and repr(now.parts[row].body.get(column))
        != repr(then[row].body.get(column) if row in then else None)
        for row in now.under[now.parent(column)]
    )


def _takes_away(edit: PlainEdit, now: PlainVersion) -> bool:
    return isinstance(edit, TakeOutPart) or (
        isinstance(edit, MovePart) and now.parts[edit.part_id].kind == COLUMN
    )


def _edit_parts(changing: Changing) -> None:
    now = changing.plain(changing.version)
    edits: list[PlainEdit] = []
    stale = False
    for _ in range(changing.dice.randint(1, 3)):
        edit = _any_edit(changing, now)
        touched = [e.part_id for e in edits]
        if edit.part_id in touched and isinstance(edit, TakeOutPart):
            continue
        # What a taken out list held, or what was in a column that moves, is
        # judged as it is before the save, so a save that also moved something
        # there is left to the other tests.
        if edits and _takes_away(edit, now):
            continue
        stale = stale or _is_stale(changing, edit)
        edits.append(edit)
        now = now.after(edit)
    result = changing.world.change(*edits)
    if stale:
        assert isinstance(result, Failure), edits
        assert result.detail is not None
        assert result.detail["check"] == "part_changed"
        assert changing.world.now() == changing.copies[-1]
        return
    assert isinstance(result, SavedVersion), (result, edits)
    assert same(plain_of(changing.saved(result)), now), edits


def _change_look(changing: Changing) -> None:
    look = changing.dice.choice((PLAIN, WARM))
    result = changing.world.saved(SetLook(changing.version, look))
    assert changing.saved(result).look == look


def _go_back(changing: Changing) -> None:
    to = changing.dice.randint(1, changing.version)
    now = changing.saved(changing.world.saved(GoBack(to, changing.version)))
    assert same(plain_of(now), changing.plain(to))


def _go_back_layout(changing: Changing) -> None:
    here, to = changing.version, changing.dice.randint(1, changing.version)
    before, then = changing.plain(here), changing.plain(to)
    now = plain_of(changing.saved(changing.world.saved(GoBackLayout(to, here))))
    assert now.look == then.look
    assert _without_rows(now) == _without_rows(then)
    for part, holds in before.parts.items():
        if part in now.parts:
            assert now.parts[part].body == holds.body
        if holds.kind != ROW:
            continue
        parent = before.parent(part)
        if parent is None or parent in then.parts:
            assert now.parent(part) == parent
        elif part in then.parts:
            assert now.parent(part) == then.parent(part)
        else:
            assert part not in now.parts
    # The layout before is one more step back away, and no row was lost.
    again = changing.world.saved(GoBackLayout(here, changing.version))
    back = plain_of(changing.saved(again))
    assert _without_rows(back) == _without_rows(before)
    assert {p: part.body for p, part in before.parts.items()}.items() <= {
        p: part.body for p, part in back.parts.items()
    }.items()


def _without_rows(version: PlainVersion) -> object:
    parts = {
        p: (part.kind, part.name, part.settings)
        for p, part in version.parts.items()
        if part.kind != ROW
    }
    under = {
        parent: tuple(p for p in below if p in parts)
        for parent, below in version.under.items()
    }
    return parts, {parent: below for parent, below in under.items() if below}


def _take_back_the_last(changing: Changing) -> None:
    last = changing.version
    if last == 1:
        return
    now = changing.saved(changing.world.saved(TakeBack(last, last)))
    assert same(plain_of(now), changing.plain(last - 1))


def _take_back_an_earlier(changing: Changing) -> None:
    if changing.version < 3:
        return
    here, taken = changing.version, changing.dice.randint(2, changing.version - 1)
    before, made = changing.parts(taken - 1), changing.parts(taken)
    result = changing.world.change(TakeBack(taken, here))
    if isinstance(result, Failure):
        # A part would be left under one that is gone.
        assert result.detail is not None
        assert result.detail["check"] == "part_changed"
        return
    changing.saved(result)
    now, held = changing.world.now(), changing.parts(here)
    parts = {part.part_id: part for part in now.parts}
    touched = {p for p in {*before, *made} if before.get(p) != made.get(p)}
    assert touched & parts.keys() == touched & before.keys()
    added = touched - before.keys()
    for part, was in held.items():
        if part in touched:
            continue
        inside = any(part in changing.plain(here).tree(p) for p in added & held.keys())
        if not inside:
            assert _said(parts[part]) == _said(was)
        elif part in before:
            assert parts[part].body == was.body
        else:
            assert part not in parts or parts[part].parent not in added
    for part in touched & before.keys() & held.keys():
        if (
            before[part].contents_since != made[part].contents_since
            if (part in made)
            else True
        ):
            if held[part].kind != ROW:
                assert parts[part].body == before[part].body
        else:
            assert parts[part].body == held[part].body


def _go_back_unread(changing: Changing) -> None:
    # Going back by a writer who read some time ago either takes nothing
    # away that was written since, or is refused.
    dice, here = changing.dice, changing.version
    read_at, to = dice.randint(1, here), dice.randint(1, here)
    edits: list[GoBack | GoBackLayout | TakeBack] = [
        GoBack(to, read_at),
        GoBackLayout(to, read_at),
    ]
    if read_at > 1:
        edits.append(TakeBack(dice.randint(2, read_at), read_at))
    edit = dice.choice(edits)
    result = changing.world.change(edit)
    if isinstance(result, Failure):
        assert result.detail is not None
        assert result.detail["check"] == "part_changed"
        assert changing.world.now() == changing.copies[-1]
        return
    after = plain_of(changing.saved(result))
    before, read = changing.plain(here), changing.plain(read_at)
    # What a version made may be made again since, and is still taken back.
    made = changing.plain(edit.version) if isinstance(edit, TakeBack) else None
    for part in before.parts:
        for column, said in _seen(before, part).items():
            if said in (_held(read, part, column), "None"):
                continue
            if made is not None and said == _seen(made, part).get(column):
                continue
            assert _seen(after, part).get(column) == said, (edit, part, column)


def _held(version: PlainVersion, part: str, column: str) -> str:
    if part not in version.parts:
        return "not there"
    body = version.parts[part].body
    return repr(body.get(column) if column else body)


def _seen(version: PlainVersion, part: str) -> dict[str, str]:
    # What a reader sees of the part's contents: of a row, the cells whose
    # column is there.
    if part not in version.parts:
        return {}
    held = version.parts[part]
    if held.kind != ROW:
        return {"": repr(held.body)}
    return {
        beside: repr(held.body.get(beside))
        for beside in version.under[version.parent(part)]
        if version.parts[beside].kind == COLUMN
    }


def _said(part: ArtifactPart) -> object:
    return part.parent, part.name, part.settings, part.body


def _check_words(changing: Changing) -> None:
    # The index must hold exactly what an index made afresh from the parts
    # of today would hold.
    connection = changing.world.connection
    now = changing.plain(changing.version)
    for part, words in connection.execute(
        "SELECT part_id, words FROM artifact_contents WHERE until IS NULL"
    ):
        if now.parts[part].kind == ROW:
            assert words == _row_words(now, part), now.parts[part]
    connection.executescript(
        """
        CREATE VIRTUAL TABLE temp.fresh USING fts5
          (words, tokenize='unicode61 remove_diacritics 2');
        INSERT INTO temp.fresh (rowid, words)
          SELECT contents_id, words FROM artifact_contents WHERE until IS NULL;
        CREATE VIRTUAL TABLE temp.fresh_words
          USING fts5vocab(temp, fresh, instance);
        CREATE VIRTUAL TABLE temp.kept_words
          USING fts5vocab(main, artifact_words, instance);
        """
    )
    fresh, kept = (
        connection.execute(
            f"SELECT term, doc, offset FROM temp.{table} ORDER BY 1, 2, 3"
        ).fetchall()
        for table in ("fresh_words", "kept_words")
    )
    assert kept == fresh
    for table in ("fresh_words", "kept_words", "fresh"):
        connection.execute(f"DROP TABLE temp.{table}")


def _row_words(now: PlainVersion, row: str) -> str:
    said: list[str] = []
    for part in now.under[now.parent(row)]:
        cell = now.parts[row].body.get(part)
        if now.parts[part].kind != COLUMN or cell is None or cell is True:
            continue
        said.append(" ".join(cell) if isinstance(cell, tuple | list) else str(cell))  # type: ignore[arg-type]
    return ", ".join(said)


STEPS: tuple[tuple[Callable[[Changing], None], int], ...] = (
    (_edit_parts, 20),
    (_change_look, 1),
    (_go_back, 1),
    (_go_back_layout, 2),
    (_take_back_the_last, 2),
    (_take_back_an_earlier, 3),
    (_go_back_unread, 3),
)


@pytest.mark.parametrize("seed", range(6))
def test_every_version_stays_what_it_was(tmp_path: Path, seed: int) -> None:
    changing = Changing(open_world(tmp_path), seed)
    steps = [step for step, _ in STEPS]
    often = [weight for _, weight in STEPS]
    for step in changing.dice.choices(steps, often, k=SAVES):
        step(changing)
        _check_words(changing)
    for version, copy in enumerate(changing.copies, 1):
        again = changing.world.at(version)
        assert (again.look, again.parts) == (copy.look, copy.parts)
    changing.world.connection.close()
