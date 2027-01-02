"""What the artifact stores leave in the file: whole saves, notes, no old words."""

import multiprocessing
import os
import signal
import sqlite3
from collections.abc import Callable, Iterator
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Any, cast

import pytest

from lamplighter.adapters.redacting import Redaction
from lamplighter.adapters.sqlite import (
    SqliteArtifactComments,
    SqliteArtifactStore,
    SqliteChangeStore,
)
from lamplighter.ports import (
    LAST,
    ROW,
    AddPart,
    ArtifactEdit,
    ByYou,
    GoBack,
    GoBackLayout,
    MovePart,
    NewComment,
    NewCommentLine,
    Secret,
    SetLook,
    SetTitle,
    ShapePart,
    TakeBack,
    TakeOutPart,
    ThingName,
    WriteCells,
    WritePart,
)
from tests.artifact_kit import (
    ARTIFACT,
    PLAIN,
    RUN,
    WARM,
    YOU,
    World,
    change,
    done,
    eating_list,
    ids,
    new,
    open_world,
    part_id,
    refusal,
    scrubbing,
    text,
)
from tests.fake_clock import FakeClock
from tests.sqlite.helpers import failure_of, opened, run

ONE, TWO, THREE = ids(1, 2, 3)
COMMENT = NewComment(
    comment_id="c-000000000001",
    artifact_id=ARTIFACT,
    part_id=ONE,
    at_version=1,
    marked=None,
    session_id=None,
    written_in_chat=True,
    text="Which bread?",
    by=YOU,
    asker="you",
    outside=False,
)
_PROCESSES = multiprocessing.get_context("forkserver")
_PROCESSES.set_forkserver_preload([__name__])
ANSWER = NewCommentLine("c-000000000001", 1, "done", "Rye.")


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    made = open_world(tmp_path)
    yield made
    made.connection.close()


def rows(connection: sqlite3.Connection) -> dict[str, list[tuple[Any, ...]]]:
    """Give every row of every table of the store, the word indexes included."""
    names = [
        name
        for (name,) in connection.execute(
            "SELECT name FROM sqlite_schema WHERE type = 'table'"
            " AND (name LIKE 'artifact%' OR name IN ('links', 'changes'))"
        )
    ]
    return {
        name: sorted(connection.execute(f"SELECT * FROM {name}").fetchall(), key=repr)
        for name in names
    }


def test_every_version_is_a_note_of_what_changed(world: World) -> None:
    world.make(text(1, "Bread"))
    world.saved(WritePart(ONE, 1, {"md": "A secret recipe"}, "A secret recipe"))
    world.saved(SetTitle("Picnic plan", "Lunch plan"))
    kept_here = replace(change(change_id="mark"), asker="kept_run", by=RUN)
    done(run(world.store.save(replace(kept_here, outside=True))))
    # It has the marks by now, so a second such save has nothing to note.
    again = replace(kept_here, outside=True, change_id="again")
    done(run(world.store.save(again)))
    assert notes(world) == [
        (1, "made", None, '{"title":"Picnic plan","type":"document"}'),
        (2, "changed", None, None),
        (3, "changed", '{"title":"Picnic plan"}', '{"title":"Lunch plan"}'),
        (
            3,
            "changed",
            '{"kept_here":false,"outside":false}',
            '{"kept_here":true,"outside":true}',
        ),
    ]


def notes(world: World) -> list[tuple[object, ...]]:
    return world.connection.execute(
        "SELECT at_version, what, was, became FROM changes ORDER BY change_id"
    ).fetchall()


def test_only_emptying_takes_the_titles_out_of_the_notes(world: World) -> None:
    world.make(text(1, "Bread"))
    run(world.store.delete(ARTIFACT, YOU, "you"))
    run(world.store.bring_back(ARTIFACT, YOU, "you"))
    run(world.store.delete(ARTIFACT, YOU, "you"))
    made = (1, "made", None, '{"title":"Picnic plan","type":"document"}')
    after = [
        (None, "deleted", None, None),
        (None, "brought_back", None, None),
        (None, "deleted", None, None),
    ]
    assert notes(world) == [made, *after]
    run(world.store.empty(ARTIFACT, YOU))
    assert notes(world) == [
        (1, "made", None, None),
        *after,
        (None, "emptied", None, None),
    ]
    changes = run(
        SqliteChangeStore(world.connection).of(ThingName("artifact", ARTIFACT))
    )
    assert isinstance(changes, tuple)
    assert [change.thing.at for change in changes] == [1, None, None, None, None]


def test_a_new_artifact_is_linked_to_its_chat_and_to_what_it_came_from(
    world: World,
) -> None:
    world.make(artifact_id="a-0000000000bb")
    source = ThingName("artifact", "a-0000000000bb", at=3)
    run(world.store.make(replace(new(), by=RUN, made_from=(source,))))
    links = world.connection.execute(
        "SELECT from_id, how, to_kind, to_id FROM links ORDER BY how"
    ).fetchall()
    assert links == [
        (ARTIFACT, "made_from", "artifact", "a-0000000000bb"),
        (ARTIFACT, "made_in", "chat", "s-lunch"),
    ]


def test_an_emptied_artifact_leaves_no_word_in_the_file(
    world: World, tmp_path: Path
) -> None:
    parts = (
        text(1, "Marmaladeone"),
        AddPart(TWO, "list", None, LAST, name="Marmaladethree"),
        AddPart(THREE, "column", TWO, LAST, name="Place"),
        AddPart(part_id(4), ROW, TWO, LAST, {THREE: "Marmaladefour"}),
    )
    run(world.store.make(replace(new(*parts), by=RUN)))
    run(world.comments.add(replace(COMMENT, text="Marmaladefive")))
    world.saved(
        WritePart(ONE, 1, {"md": "x"}, "x"),
        SetTitle("Picnic plan", "Marmaladesix"),
        SetLook(1, replace(WARM, name="Marmaladeseven")),
        ShapePart(TWO, 1, "x", {"note": "Marmaladeeight"}),
    )
    run(world.store.save(replace(change(), line="Marmaladenine")))
    assert b"armalade" in _file(world, tmp_path)
    run(world.store.delete(ARTIFACT, YOU, "you"))
    for _ in range(2):
        run(world.store.empty(ARTIFACT, YOU))
    assert b"armalade" not in _file(world, tmp_path).lower()
    left = world.connection.execute(
        "SELECT what FROM changes WHERE was IS NOT NULL OR became IS NOT NULL"
    )
    assert left.fetchall() == []
    emptied = "SELECT count(*) FROM changes WHERE what = 'emptied'"
    assert world.connection.execute(emptied).fetchone() == (1,)
    assert world.connection.execute("SELECT count(*) FROM links").fetchone() == (0,)


def test_a_long_text_pasted_between_two_parts_gets_short_places(world: World) -> None:
    world.make(text(1, "Bread"), text(2, "Cheese"))
    pasted = [text(100 + n, "Jam") for n in range(500)]
    world.saved(
        *(
            replace(part, after=ONE if n == 0 else pasted[n - 1].part_id)
            for n, part in enumerate(pasted)
        )
    )
    longest = "SELECT max(length(place)) FROM artifact_layouts"
    assert world.connection.execute(longest).fetchone()[0] <= 12
    assert [p.part_id for p in world.now().parts][1:-1] == [p.part_id for p in pasted]


def test_a_changed_word_leaves_the_search_index(world: World, tmp_path: Path) -> None:
    world.make(text(1, "Bread"))
    world.saved(SetTitle("Picnic plan", "Zucchini"))
    world.saved(SetTitle("Zucchini", "Lunch"))
    index = world.connection.execute("SELECT block FROM artifact_titles_data")
    assert all(b"zucchini" not in block for (block,) in index)


def test_an_emptied_artifact_is_gone_from_the_file_and_its_log_at_once(
    world: World, tmp_path: Path
) -> None:
    world.make(text(1, "Marmalade"))
    run(world.store.delete(ARTIFACT, YOU, "you"))
    run(world.store.empty(ARTIFACT, YOU))
    for name in ("state.db", "state.db-wal"):
        assert b"armalade" not in (tmp_path / name).read_bytes(), name


def test_parts_put_one_by_one_in_front_of_each_other_get_short_places(
    world: World,
) -> None:
    world.make(text(1, "Bread"), text(2, "Cheese"))
    world.saved(*(replace(text(100 + n, "Jam"), after=ONE) for n in range(400)))
    longest = "SELECT max(length(place)) FROM artifact_layouts"
    assert world.connection.execute(longest).fetchone()[0] <= 120
    given = [part.part_id for part in world.now().parts]
    assert given == [ONE, *(part_id(499 - n) for n in range(400)), TWO]


def test_a_place_that_got_too_long_takes_no_more_parts(world: World) -> None:
    world.make(text(1, "Bread"), text(2, "Cheese"))
    world.connection.execute(
        "UPDATE artifact_layouts SET place = (SELECT place FROM artifact_layouts"
        " WHERE part_id = ?) || ? WHERE part_id = ?",
        (ONE, "0" * 1_991 + "1", TWO),
    )
    assert refusal(world.change(replace(text(3, "Jam"), after=ONE)))[0] == "too_large"
    world.saved(text(3, "Jam"))


@pytest.mark.parametrize(
    "damage",
    [
        "UPDATE artifact_contents SET body = 'x' WHERE part_id = 'p-00000000000a'",
        "UPDATE artifact_contents SET body = '[]' WHERE part_id = 'p-00000000000a'",
        "DELETE FROM artifact_looks",
        "DELETE FROM artifact_contents",
        "UPDATE artifact_layouts SET parent = 'p-000000000099'"
        " WHERE part_id = 'p-00000000000a'",
    ],
)
def test_a_damaged_row_is_a_failure_and_not_a_part_left_out(
    world: World, damage: str
) -> None:
    world.make(*eating_list(1))
    world.connection.execute(damage)
    assert failure_of(run(world.library.get(ARTIFACT))).kind == "fatal"
    if "parent" not in damage and damage != "DELETE FROM artifact_contents":
        edit = WriteCells(part_id(10), 1, {TWO: "Cafe Zero"})
        assert failure_of(world.change(edit)).kind == "fatal"
    if "contents" in damage:
        part = run(world.library.part_at(ARTIFACT, 1, part_id(10)))
        assert failure_of(part).kind == "fatal"


def test_a_comment_without_its_first_line_is_a_failure(world: World) -> None:
    world.make(text(1, "Bread"))
    run(world.comments.add(COMMENT))
    world.connection.execute("DELETE FROM artifact_comment_lines")
    assert failure_of(run(world.comments.add(COMMENT))).kind == "fatal"


def _file(world: World, folder: Path) -> bytes:
    world.connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    return (folder / "state.db").read_bytes()


def _on_hit(hits: list[str]) -> Callable[[str, str], None]:
    return lambda store, _name: hits.append(store)


def test_a_saved_key_is_never_in_an_artifact(world: World, tmp_path: Path) -> None:
    key = "made-up-key-0000"
    hits: list[str] = []
    redaction = Redaction((Secret("anthropic", key),), _on_hit(hits))
    scrubbed = scrubbing(world, redaction)
    part = AddPart(ONE, "text", None, LAST, {"md": key}, key, key, {key: key})
    keyed = ByYou(f"app {key}")
    made = replace(new(part), title=f"The {key}", line=key, by=keyed)
    look = replace(PLAIN, name=key)
    done(run(scrubbed.store.make(replace(made, look=look))))
    run(scrubbed.comments.add(replace(COMMENT, text=key, by=keyed)))
    edits = (
        WritePart(ONE, 1, {"md": [key]}, key),
        ShapePart(ONE, 1, key, {"a": key}),
        SetTitle(f"The {key}", f"A {key}"),
        SetLook(1, replace(WARM, name=key)),
        AddPart(TWO, "list", None, LAST),
        AddPart(THREE, "column", TWO, LAST),
        AddPart(part_id(4), ROW, TWO, LAST, {THREE: key}),
    )
    answer = replace(ANSWER, text=key)
    saved = replace(change(*edits), line=key, comment_line=answer, by=keyed)
    first = done(run(scrubbed.store.save(saved)))
    assert run(scrubbed.store.save(saved)) == first
    run(scrubbed.comments.add_line(replace(answer, after=2), keyed, "you", False))
    scrubbed.saved(WriteCells(part_id(4), 2, {THREE: f"{key}!"}))
    run(scrubbed.store.delete(ARTIFACT, keyed, "you"))
    run(scrubbed.store.bring_back(ARTIFACT, keyed, "you"))
    assert key.encode() not in _file(world, tmp_path)
    assert b"app <secret anthropic>" in _file(world, tmp_path)
    assert world.now().head.title == "A <secret anthropic>"
    assert set(hits) == {"artifact store", "artifact comments"}
    # A font's name is not free text, so it is refused and not changed.
    font = SetLook(2, replace(PLAIN, text_font="Georgia"))
    hidden = Redaction((Secret("font", "Georgia"),), _on_hit(hits))
    refused = scrubbing(world, hidden).change(font)
    assert refusal(refused)[0] == "invalid_input"


class StoppingConnection:
    """A connection whose process is killed just before one of its statements."""

    def __init__(self, inner: sqlite3.Connection, stop_at: int) -> None:
        self.inner = inner
        self.left = stop_at

    def execute(self, sql: str, parameters: Any = ()) -> sqlite3.Cursor:
        if self.left == 0:
            os.kill(os.getpid(), signal.SIGKILL)
        self.left -= 1
        return self.inner.execute(sql, parameters)

    def __getattr__(self, name: str) -> object:
        return getattr(self.inner, name)


def _make(store: SqliteArtifactStore, comments: SqliteArtifactComments) -> None:
    del comments
    run(store.make(replace(new(text(1, "Bread")), artifact_id="a-00000000000b")))


def _save(store: SqliteArtifactStore, comments: SqliteArtifactComments) -> None:
    del comments
    edits = change(
        WriteCells(part_id(10), 1, {TWO: "Cafe Zero"}),
        MovePart(part_id(11), 1, ONE, "first"),
        SetTitle("Picnic plan", "Lunch plan"),
        SetLook(1, WARM),
    )
    run(store.save(replace(edits, outside=True, comment_line=ANSWER)))


def _go_back(store: SqliteArtifactStore, comments: SqliteArtifactComments) -> None:
    del comments
    run(store.save(change(text(50, "Jam"), GoBack(1, 1))))


def _delete(store: SqliteArtifactStore, comments: SqliteArtifactComments) -> None:
    del comments
    run(store.delete(ARTIFACT, YOU, "you"))


def _comment(store: SqliteArtifactStore, comments: SqliteArtifactComments) -> None:
    del store
    other = replace(COMMENT, comment_id="c-000000000002", outside=True)
    run(comments.add(other))


def _answer(store: SqliteArtifactStore, comments: SqliteArtifactComments) -> None:
    del store
    run(comments.add_line(ANSWER, RUN, "kept_run", True))


type Act = Callable[[SqliteArtifactStore, SqliteArtifactComments], None]


@pytest.mark.parametrize("act", [_make, _save, _go_back, _delete, _comment, _answer])
def test_a_kill_at_any_statement_leaves_all_of_a_save_or_none(
    tmp_path: Path, act: Act
) -> None:
    world = open_world(tmp_path)
    world.make(*eating_list())
    run(world.comments.add(COMMENT))
    before = rows(world.connection)
    world.connection.close()
    for stop_at in range(200):
        killed = _in_a_process_killed_at(tmp_path / "state.db", act, stop_at)
        again = opened(tmp_path / "state.db")
        after = rows(again)
        again.close()
        if not killed:
            assert after != before
            return
        assert after == before, stop_at
    pytest.fail("the act never ended")


def _in_a_process_killed_at(path: Path, act: Act, stop_at: int) -> bool:
    # A fork server is a process with one thread, so a fork of it is safe
    # also when the test runner has several.
    child = _PROCESSES.Process(target=_act_until_killed, args=(path, act, stop_at))
    child.start()
    child.join()
    assert child.exitcode in (0, -signal.SIGKILL)
    return child.exitcode != 0


def _act_until_killed(path: Path, act: Act, stop_at: int) -> None:
    connection = cast(sqlite3.Connection, StoppingConnection(opened(path), stop_at))
    clock = FakeClock()
    act(
        SqliteArtifactStore(connection, clock, 20_000),
        SqliteArtifactComments(connection, clock, 20_000),
    )


@pytest.mark.parametrize(
    "edit",
    [
        WritePart(part_id(20), 1, {"md": "Rolls"}, "Rolls"),
        MovePart(part_id(20), 1, None, part_id(30)),
        WriteCells(part_id(11), 1, {TWO: "Cafe Zero"}),
        AddPart(part_id(9_999), ROW, ONE, LAST, {TWO: "Cafe"}),
        GoBack(1, 1),
    ],
)
def test_a_save_in_a_long_artifact_costs_what_it_costs_in_a_short_one(
    tmp_path: Path, edit: ArtifactEdit
) -> None:
    short = _work_of_a_save(tmp_path / "short", 30, edit)
    long = _work_of_a_save(tmp_path / "long", 3_000, edit)
    # Going through the paragraphs or the rows would take several steps for
    # each. The word index tidies itself now and then, which takes some too.
    assert long < short + 2 * 3_000


# The parts to make an artifact with, and the saves to make after that.
type Work = tuple[tuple[AddPart, ...], tuple[tuple[ArtifactEdit, ...], ...]]


def _a_cell_in_each_row(size: int) -> Work:
    cells = (WriteCells(part_id(10 + n), 1, {THREE: "seen"}) for n in range(size))
    return eating_list(size), (tuple(cells),)


def _a_chain_goes_and_comes_back(size: int) -> Work:
    return _chain(size), ((TakeOutPart(ONE, 1), GoBack(1, 1)),)


def _a_chain_goes_by_its_layout(size: int) -> Work:
    return (), ((*_chain(size), GoBackLayout(1, 1)),)


def _a_chain_is_taken_back(size: int) -> Work:
    return (), (_chain(size), (TakeBack(2, 2),))


def _chain(size: int) -> tuple[AddPart, ...]:
    # Each part is under the one before it.
    return tuple(
        AddPart(part_id(n), "box", part_id(n - 1) if n > 1 else None, LAST)
        for n in range(1, size + 1)
    )


@pytest.mark.parametrize(
    "work_for",
    [
        _a_cell_in_each_row,
        _a_chain_goes_and_comes_back,
        _a_chain_goes_by_its_layout,
        _a_chain_is_taken_back,
    ],
)
def test_twice_the_parts_take_about_twice_the_work(
    tmp_path: Path, work_for: Callable[[int], Work]
) -> None:
    steps: list[int] = []
    for size in (200, 400):
        folder = tmp_path / str(size)
        folder.mkdir()
        world = open_world(folder)
        parts, saves = work_for(size)
        steps.append(_steps_of(world, partial(world.make, *parts)))
        for edits in saves:
            steps[-1] += _steps_of(world, partial(world.saved, *edits))
        world.connection.close()
    assert steps[1] < 2.6 * steps[0]


def test_the_versions_of_a_long_artifact_are_read_as_fast(tmp_path: Path) -> None:
    # Twice the versions take about twice the steps, however many parts.
    few, many, long = (
        _steps_of_versions(tmp_path / str(n), parts, versions)
        for n, (parts, versions) in enumerate(((1, 100), (1, 200), (1_000, 100)))
    )
    assert many < 2.6 * few
    assert long < few + 200


def _steps_of_versions(folder: Path, parts: int, versions: int) -> int:
    folder.mkdir()
    world = open_world(folder)
    world.make(*(text(n, "Bread") for n in range(1, parts + 1)))
    for version in range(1, versions):
        world.saved(WritePart(ONE, version, {"md": str(version)}))
    steps = _steps_of(world, lambda: run(world.library.versions(ARTIFACT)))
    world.connection.close()
    return steps


def _steps_of(world: World, act: Callable[[], object]) -> int:
    # SQLite's own steps, so the answer is the same on every machine.
    steps: list[None] = []
    world.connection.set_progress_handler(lambda: steps.append(None), 1)
    act()
    world.connection.set_progress_handler(None, 0)
    return len(steps)


def _work_of_a_save(folder: Path, length: int, edit: ArtifactEdit) -> int:
    folder.mkdir()
    world = open_world(folder)
    listed = eating_list(rows=2)
    rows = [
        AddPart(part_id(5_000 + n), ROW, ONE, LAST, {TWO: "Cafe"})
        for n in range(length)
    ]
    world.make(*listed, *rows, *(text(20 + n, "Bread") for n in range(length)))
    steps = _steps_of(world, lambda: world.saved(edit))
    world.connection.close()
    return steps
