"""An undo saved at your yes, and carried out to its end from its saved plan."""

import os
import shutil
from pathlib import Path

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.core import run_turn
from lamplighter.core.day_tally import NONE_REACHED
from lamplighter.core.harness_texts import undo_note
from lamplighter.core.next_move import FinishRouting, FinishUndo, next_move
from lamplighter.core.recovery import unfinished_work
from lamplighter.core.run_ending import TurnEnd
from lamplighter.core.run_view import view_of
from lamplighter.core.transcript import rebuild_messages
from lamplighter.core.undo_plan import UndoScope
from lamplighter.core.undo_saved import PLAN_TYPE, plan_bytes, plan_hash, saved_plan
from lamplighter.core.undo_step import (
    CHANGED_AFTER_PLAN,
    CHANGED_WHILE_PUT_BACK,
    NEWER_NOT_UNDONE,
    finish_undo,
    save_undo,
)
from lamplighter.ports import (
    BlobHandle,
    Failure,
    PutBack,
    TextPart,
    Undoer,
    to_plain,
)
from tests.loop_kit import in_order
from tests.model_by_request import ModelByRequest
from tests.run_history import AT, SESSION, SPEC, History, inbound, row
from tests.undo_kit import FailingPutBack, WatchedPutBack, run, tree, undoing

OLD = b"Made-up words that were there.\n"
NEW = b"Made-up words a command wrote.\n"


def lay_out(work: Path) -> None:
    """A made-up project: a folder, files of each mode, and a link."""
    (work / "notes").mkdir()
    (work / "notes" / "plan.md").write_bytes(OLD)
    (work / "gone.txt").write_bytes(OLD)
    (work / "run.sh").write_bytes(b"echo made-up\n")
    os.chmod(work / "run.sh", 0o755)
    os.symlink("notes/plan.md", work / "latest")


def every_kind_of_change(work: Path) -> None:
    (work / "notes" / "plan.md").write_bytes(NEW)
    (work / "gone.txt").unlink()
    os.chmod(work / "run.sh", 0o644)
    (work / "latest").unlink()
    os.symlink("run.sh", work / "latest")
    (work / "built" / "deep").mkdir(parents=True)
    (work / "built" / "deep" / "out.txt").write_bytes(NEW)


def test_a_saved_plan_reads_back_as_the_plan_it_was(tmp_path: Path) -> None:
    undo = undoing(tmp_path)
    lay_out(undo.work)
    undo.command(every_kind_of_change)
    plan = undo.plan()
    assert saved_plan(plan_bytes(plan)) == plan
    assert plan_hash(plan) == plan_hash(saved_plan(plan_bytes(plan)))


def test_save_undo_puts_the_plan_then_names_it_in_undo_planned(tmp_path: Path) -> None:
    undo = undoing(tmp_path)
    lay_out(undo.work)
    undo.command(every_kind_of_change)
    plan = undo.plan()
    before = len(undo.events())
    seq = run(save_undo(undo.events(), plan, undo.undo_deps))
    assert seq == before + 1
    planned = undo.events()[-1]
    handle = BlobHandle(plan_hash(plan), len(plan_bytes(plan)), PLAN_TYPE)
    assert (planned.type, planned.run_id) == ("undo_planned", None)
    assert planned.payload == {
        "plan": to_plain(handle),
        "plan_hash": plan_hash(plan),
        "answered_by": "you",
        "planned": 1,
    }
    assert len(plan.items) == 1
    assert run(undo.loop.blobs.get(handle)) == plan_bytes(plan)


def _with_open_run(asking: bool) -> History:
    history = History()
    history.start().answered()
    history.start("Again.", "m2", run_id="run-2")
    if asking:
        history.add(
            "approval_asked",
            {
                "approval_id": "q-1",
                "reply_seq": 9,
                "call_index": 0,
                "call_id": "call_a",
                "action_hash": "a" * 64,
                "summary": "write a made-up file",
                "expires_at": "2026-11-27T07:35:12.345Z",
                "rule_id": "made-up-rule",
            },
        )
    return history


@pytest.mark.parametrize(
    ("asking", "text"),
    [
        (
            True,
            "Run 2 of this session is still open. Answer its question or stop it,"
            " then undo.",
        ),
        (
            False,
            "This session has a run working. Wait for it to end, or stop it,"
            " then undo.",
        ),
    ],
)
def test_save_undo_is_refused_while_a_run_is_open(
    tmp_path: Path, asking: bool, text: str
) -> None:
    undo = undoing(tmp_path)
    lay_out(undo.work)
    undo.command(every_kind_of_change)
    plan = undo.plan()
    refused = run(save_undo(_with_open_run(asking).events, plan, undo.undo_deps))
    assert isinstance(refused, Failure)
    assert (refused.kind, refused.effect, refused.message) == ("conflict", "none", text)
    assert not run(undo.loop.blobs.exists(BlobHandle(plan_hash(plan), 1, PLAN_TYPE)))
    assert undo.of_type("undo_planned") == []


def test_save_undo_is_refused_while_an_undo_is_pending(tmp_path: Path) -> None:
    undo = undoing(tmp_path)
    lay_out(undo.work)
    undo.command(every_kind_of_change)
    undo.saved(undo.plan())
    refused = run(save_undo(undo.events(), undo.plan(), undo.undo_deps))
    assert isinstance(refused, Failure)
    assert refused.kind == "conflict"
    assert refused.message == "An earlier undo of this session is not finished yet."
    assert len(undo.of_type("undo_planned")) == 1


def test_an_undo_puts_every_kind_of_change_back(tmp_path: Path) -> None:
    undo = undoing(tmp_path)
    lay_out(undo.work)
    was = tree(undo.work)
    effect = undo.command(every_kind_of_change)
    plan = undo.plan()
    pending = undo.saved(plan)
    assert undo.finish() is None
    assert tree(undo.work) == was
    own = next(row for row in undo.rows() if row.action.tool == "undo")
    assert (own.state, own.result and own.result.output) == (
        "done",
        {"paths": len(plan.items[0].paths)},
    )
    assert own.action.reply_seq == pending.planned_seq
    assert own.action.args == {"effect_id": effect.effect_id}
    assert own.action.action_hash == pending.plan_hash
    assert own.probe == {
        "kind": "undo_item",
        "v": 1,
        "plan": to_plain(pending.plan),
        "item": 0,
    }
    undone = undo.row(effect.effect_id)
    assert (undone.state, undone.undone_by) == ("undone", own.effect_id)
    [ended] = undo.of_type("effects_undone")
    assert ended.payload == {
        "planned_seq": pending.planned_seq,
        "plan_hash": pending.plan_hash,
        "undone": [effect.effect_id],
        "stopped": [],
        "scope": {"run": 1, "and_later": True, "effect_id": None},
        "left": 0,
    }
    assert ended.run_id is None
    view = view_of(undo.events())
    assert not isinstance(view, Failure) and view.pending_undo is None


def _read_only_folder_made(work: Path) -> None:
    (work / "locked").mkdir()
    (work / "locked" / "inner").mkdir()
    (work / "locked" / "inner" / "a.txt").write_bytes(NEW)
    os.chmod(work / "locked" / "inner", 0o500)
    os.chmod(work / "locked", 0o555)


def _read_only_folder_removed(work: Path) -> None:
    os.chmod(work / "shelf" / "inner", 0o700)
    os.chmod(work / "shelf", 0o700)
    shutil.rmtree(work / "shelf")


def _file_in_a_read_only_folder_changed(work: Path) -> None:
    os.chmod(work / "shelf" / "inner", 0o700)
    (work / "shelf" / "inner" / "a.txt").write_bytes(NEW)
    (work / "shelf" / "inner" / "b.txt").write_bytes(NEW)
    os.chmod(work / "shelf" / "inner", 0o500)


def _shelf(work: Path) -> None:
    (work / "shelf" / "inner").mkdir(parents=True)
    (work / "shelf" / "inner" / "a.txt").write_bytes(OLD)
    os.chmod(work / "shelf" / "inner", 0o500)
    os.chmod(work / "shelf", 0o555)


@pytest.mark.parametrize(
    ("start", "change"),
    [
        (None, _read_only_folder_made),
        (_shelf, _read_only_folder_removed),
        (_shelf, _file_in_a_read_only_folder_changed),
    ],
)
def test_read_only_folders_are_written_in_and_keep_their_modes(
    tmp_path: Path, start: object, change: object
) -> None:
    undo = undoing(tmp_path)
    if callable(start):
        start(undo.work)
    was = tree(undo.work)
    assert callable(change)
    effect = undo.command(change)
    plan = undo.plan()
    assert [item.heading for item in plan.items] == ["will_undo"]
    undo.saved(plan)
    assert undo.finish() is None
    assert tree(undo.work) == was
    assert undo.row(effect.effect_id).state == "undone"


def test_items_are_undone_newest_first_from_the_one_plan(tmp_path: Path) -> None:
    undo = undoing(tmp_path)
    lay_out(undo.work)
    was = tree(undo.work)
    first = undo.command(lambda work: (work / "notes" / "plan.md").write_bytes(NEW))
    second = undo.command(lambda work: (work / "notes" / "plan.md").unlink())
    third = undo.command(lambda work: os.chmod(work / "notes", 0o500))
    plan = undo.plan()
    ids = [item.effect_id for item in plan.items]
    assert ids == [third.effect_id, second.effect_id, first.effect_id]
    undo.saved(plan)
    assert undo.finish() is None
    assert tree(undo.work) == was
    [ended] = undo.of_type("effects_undone")
    assert ended.payload["undone"] == ids


def test_an_effect_is_undone_once(tmp_path: Path) -> None:
    undo = undoing(tmp_path)
    undo.command(lambda work: (work / "f.txt").write_bytes(NEW))
    undo.command(lambda work: (work / "f.txt").unlink())
    undo.saved(undo.plan())
    assert undo.finish() is None
    assert undo.plan().items == ()


def test_a_path_changed_after_the_plan_stops_its_item_with_nothing_written(
    tmp_path: Path,
) -> None:
    undo = undoing(tmp_path)
    lay_out(undo.work)
    older = undo.command(lambda work: (work / "tea.txt").write_bytes(NEW))
    newer = undo.command(every_kind_of_change)
    undo.saved(undo.plan())
    (undo.work / "notes" / "plan.md").write_bytes(b"Made-up words you wrote.\n")
    after_your_edit = tree(undo.work)
    assert undo.finish() is None
    own = [row for row in undo.rows() if row.action.tool == "undo"]
    assert [row.state for row in own] == ["failed", "done"]
    assert own[0].result is not None
    assert own[0].result.output == {
        "stopped_at": "notes/plan.md",
        "why": CHANGED_AFTER_PLAN,
        "put_back": [],
        "left_open": [],
    }
    assert undo.row(newer.effect_id).state == "done"
    assert undo.row(older.effect_id).state == "undone"
    del after_your_edit["tea.txt"]
    assert tree(undo.work) == after_your_edit
    [ended] = undo.of_type("effects_undone")
    assert ended.payload["undone"] == [older.effect_id]
    assert ended.payload["stopped"] == [
        {
            "effect_id": newer.effect_id,
            "path": "notes/plan.md",
            "why": CHANGED_AFTER_PLAN,
        }
    ]
    assert ended.payload["left"] == 1


def test_a_folder_changed_after_the_plan_stops_its_item(tmp_path: Path) -> None:
    undo = undoing(tmp_path)
    lay_out(undo.work)
    undo.command(lambda work: (work / "notes" / "plan.md").write_bytes(NEW))
    undo.saved(undo.plan())
    os.chmod(undo.work / "notes", 0o750)
    assert undo.finish() is None
    [own] = [row for row in undo.rows() if row.action.tool == "undo"]
    assert own.result is not None
    assert own.result.output == {
        "stopped_at": "notes",
        "why": CHANGED_AFTER_PLAN,
        "put_back": [],
        "left_open": [],
    }
    assert (undo.work / "notes" / "plan.md").read_bytes() == NEW


def test_an_older_item_that_needed_a_newer_one_undone_stops_too(
    tmp_path: Path,
) -> None:
    undo = undoing(tmp_path)
    lay_out(undo.work)
    older = undo.command(lambda work: (work / "gone.txt").write_bytes(NEW))
    newer = undo.command(lambda work: (work / "gone.txt").unlink())
    undo.command(lambda work: (work / "notes" / "plan.md").write_bytes(NEW))
    undo.saved(undo.plan())
    # The newest is undone. The next stops on your edit, so the oldest
    # meets your file where its plan saw the file that one would put back.
    (undo.work / "gone.txt").write_bytes(b"Made-up words you wrote.\n")
    assert undo.finish() is None
    [ended] = undo.of_type("effects_undone")
    assert ended.payload["stopped"] == [
        {"effect_id": newer.effect_id, "path": "gone.txt", "why": CHANGED_AFTER_PLAN},
        {"effect_id": older.effect_id, "path": "gone.txt", "why": NEWER_NOT_UNDONE},
    ]
    assert (undo.work / "gone.txt").read_bytes() == b"Made-up words you wrote.\n"


def test_an_older_item_never_finishes_a_folder_a_stopped_newer_one_changed(
    tmp_path: Path,
) -> None:
    refused = PutBack("failed", "Made-up refusal")
    undo = undoing(tmp_path, lambda inner: FailingPutBack(inner, "z.txt", refused))
    (undo.work / "shelf").mkdir()
    os.chmod(undo.work / "shelf", 0o555)
    (undo.work / "z.txt").write_bytes(OLD)
    older = undo.command(new_file_on_the_shelf)

    def opened_for_good(work: Path) -> None:
        os.chmod(work / "shelf", 0o755)
        (work / "z.txt").write_bytes(NEW)

    newer = undo.command(opened_for_good)
    undo.saved(undo.plan())
    assert undo.finish() is None
    # The newer stops at z.txt before the shelf's mode. The older one's
    # plan saw the shelf at 0o555, as the newer would leave it, so putting
    # its file back would half undo the newer effect.
    assert undo.row(newer.effect_id).state == "done"
    assert undo.row(older.effect_id).state == "done"
    assert os.lstat(undo.work / "shelf").st_mode & 0o777 == 0o755
    assert (undo.work / "shelf" / "b.txt").exists()
    [ended] = undo.of_type("effects_undone")
    assert ended.payload["stopped"] == [
        {"effect_id": newer.effect_id, "path": "z.txt", "why": "Made-up refusal"},
        {"effect_id": older.effect_id, "path": "shelf", "why": NEWER_NOT_UNDONE},
    ]


def test_a_stop_on_a_first_pass_leaves_a_folder_you_opened(tmp_path: Path) -> None:
    undo = undoing(tmp_path)
    read_only_shelf(undo.work)

    def edited(work: Path) -> None:
        os.chmod(work / "shelf", 0o755)
        (work / "shelf" / "a.txt").write_bytes(NEW)
        os.chmod(work / "shelf", 0o555)

    undo.command(edited)
    undo.saved(undo.plan())
    # You open the read-only shelf to edit its file after the plan.
    os.chmod(undo.work / "shelf", 0o755)
    (undo.work / "shelf" / "a.txt").write_bytes(b"Made-up words you wrote.\n")
    assert undo.finish() is None
    [own] = [row for row in undo.rows() if row.action.tool == "undo"]
    assert own.result is not None
    assert own.result.output == {
        "stopped_at": "shelf/a.txt",
        "why": CHANGED_AFTER_PLAN,
        "put_back": [],
        "left_open": [],
    }
    assert os.lstat(undo.work / "shelf").st_mode & 0o777 == 0o755


def test_a_write_that_fails_part_way_says_what_was_put_back(tmp_path: Path) -> None:
    refusal = PutBack("failed", "made-up.txt could not be put back: Made-up refusal")

    def failing(inner: Undoer) -> Undoer:
        return FailingPutBack(inner, "made-up.txt", refusal)

    undo = undoing(tmp_path, failing)
    effect = undo.command(
        lambda work: [
            (work / name).write_bytes(NEW) for name in ("a.txt", "made-up.txt")
        ]
    )
    undo.saved(undo.plan())
    assert undo.finish() is None
    [own] = [row for row in undo.rows() if row.action.tool == "undo"]
    assert own.state == "failed" and own.result is not None
    assert own.result.output == {
        "stopped_at": "made-up.txt",
        "why": refusal.why,
        "put_back": ["a.txt"],
        "left_open": [],
    }
    assert undo.row(effect.effect_id).state == "done"
    assert sorted(os.listdir(undo.work)) == ["made-up.txt"]


def test_a_path_that_changes_while_it_is_put_back_stops_the_item(
    tmp_path: Path,
) -> None:
    def changing(inner: Undoer) -> Undoer:
        return FailingPutBack(inner, "a.txt", PutBack("changed_since"))

    undo = undoing(tmp_path, changing)
    undo.command(lambda work: (work / "a.txt").write_bytes(NEW))
    undo.saved(undo.plan())
    assert undo.finish() is None
    [own] = [row for row in undo.rows() if row.action.tool == "undo"]
    assert own.result is not None
    assert own.result.output["why"] == CHANGED_WHILE_PUT_BACK


@pytest.mark.parametrize("kind", ["file", "link"])
def test_a_path_left_between_its_sides_by_a_kill_is_carried_on(
    kind: str, tmp_path: Path
) -> None:
    undo = undoing(tmp_path)
    if kind == "file":
        (undo.work / "d").write_bytes(OLD)
    else:
        os.symlink("made-up/target", undo.work / "d")
    was = tree(undo.work)

    def folder_in_its_place(work: Path) -> None:
        (work / "d").unlink()
        (work / "d").mkdir()
        (work / "d" / "x.txt").write_bytes(NEW)

    effect = undo.command(folder_in_its_place)
    undo.saved(undo.plan())
    # As a pass killed after its removals leaves it: the folder gone, and
    # the file or link not made yet.
    shutil.rmtree(undo.work / "d")
    assert undo.finish() is None
    [own] = [row for row in undo.rows() if row.action.tool == "undo"]
    assert own.state == "done", own.result
    assert undo.row(effect.effect_id).state == "undone"
    assert tree(undo.work) == was


def read_only_shelf(undo_work: Path) -> None:
    (undo_work / "shelf").mkdir()
    (undo_work / "shelf" / "a.txt").write_bytes(OLD)
    os.chmod(undo_work / "shelf", 0o555)


def new_file_on_the_shelf(work: Path) -> None:
    os.chmod(work / "shelf", 0o755)
    (work / "shelf" / "b.txt").write_bytes(NEW)
    os.chmod(work / "shelf", 0o555)


REFUSED = PutBack("failed", "shelf/b.txt could not be put back: Made-up refusal")


def test_a_folder_opened_for_an_item_that_stops_is_closed_again(
    tmp_path: Path,
) -> None:
    def refusing(inner: Undoer) -> Undoer:
        return FailingPutBack(inner, "shelf/b.txt", REFUSED)

    undo = undoing(tmp_path, refusing)
    read_only_shelf(undo.work)
    undo.command(new_file_on_the_shelf)
    undo.saved(undo.plan())
    assert undo.finish() is None
    [own] = [row for row in undo.rows() if row.action.tool == "undo"]
    assert own.result is not None
    assert own.result.output == {
        "stopped_at": "shelf/b.txt",
        "why": REFUSED.why,
        "put_back": [],
        "left_open": [],
    }
    assert os.lstat(undo.work / "shelf").st_mode & 0o777 == 0o555


def test_a_folder_that_cannot_be_closed_again_is_named(tmp_path: Path) -> None:
    def refusing(inner: Undoer) -> Undoer:
        # The shelf's first write, its owner's bits, goes through. The
        # second, closing it again, is refused.
        stops = FailingPutBack(inner, "shelf/b.txt", REFUSED)
        return FailingPutBack(stops, "shelf", PutBack("failed", "Made-up"), after=1)

    undo = undoing(tmp_path, refusing)
    read_only_shelf(undo.work)
    undo.command(new_file_on_the_shelf)
    undo.saved(undo.plan())
    assert undo.finish() is None
    [own] = [row for row in undo.rows() if row.action.tool == "undo"]
    assert own.result is not None
    assert own.result.output["left_open"] == ["shelf"]
    assert os.lstat(undo.work / "shelf").st_mode & 0o777 == 0o755


def test_a_folder_whose_own_put_back_opens_it_is_left_put_back(
    tmp_path: Path,
) -> None:
    def refusing(inner: Undoer) -> Undoer:
        return FailingPutBack(inner, "shelf/b.txt", REFUSED)

    undo = undoing(tmp_path, refusing)
    (undo.work / "shelf").mkdir()
    (undo.work / "shelf" / "a.txt").write_bytes(OLD)

    def made_read_only(work: Path) -> None:
        (work / "shelf" / "b.txt").write_bytes(NEW)
        os.chmod(work / "shelf", 0o555)

    undo.command(made_read_only)
    undo.saved(undo.plan())
    assert undo.finish() is None
    [own] = [row for row in undo.rows() if row.action.tool == "undo"]
    assert own.result is not None
    # Its owner's bits give the shelf its mode before the command, so a
    # stop does not take them away again.
    assert own.result.output == {
        "stopped_at": "shelf/b.txt",
        "why": REFUSED.why,
        "put_back": ["shelf"],
        "left_open": [],
    }
    assert os.lstat(undo.work / "shelf").st_mode & 0o777 == 0o755


def test_a_folder_changed_as_it_is_opened_stops_the_item(tmp_path: Path) -> None:
    def changing(path: str) -> None:
        if path == "shelf":
            os.chmod(undo.work / "shelf", 0o750)

    undo = undoing(tmp_path, lambda inner: WatchedPutBack(inner, changing))
    read_only_shelf(undo.work)
    undo.command(new_file_on_the_shelf)
    undo.saved(undo.plan())
    assert undo.finish() is None
    [own] = [row for row in undo.rows() if row.action.tool == "undo"]
    assert own.result is not None
    assert own.result.output == {
        "stopped_at": "shelf",
        "why": CHANGED_WHILE_PUT_BACK,
        "put_back": [],
        "left_open": [],
    }
    assert os.lstat(undo.work / "shelf").st_mode & 0o777 == 0o750
    assert (undo.work / "shelf" / "b.txt").exists()


def test_a_store_failure_while_a_folder_is_closed_stops_the_pass(
    tmp_path: Path,
) -> None:
    down = Failure("unavailable", "none", "The made-up store is down.", "test")

    def refusing(inner: Undoer) -> Undoer:
        stops = FailingPutBack(inner, "shelf/b.txt", REFUSED)
        return FailingPutBack(stops, "shelf", down, after=1)

    undo = undoing(tmp_path, refusing)
    read_only_shelf(undo.work)
    undo.command(new_file_on_the_shelf)
    undo.saved(undo.plan())
    assert undo.finish() == down
    [own] = [row for row in undo.rows() if row.action.tool == "undo"]
    assert own.state == "intended"


def made_and_gone(undo_work: Path) -> None:
    (undo_work / "shelf" / "gone").mkdir(parents=True)
    (undo_work / "shelf" / "gone" / "a.txt").write_bytes(OLD)
    os.chmod(undo_work / "shelf" / "gone", 0o555)
    os.chmod(undo_work / "shelf", 0o555)


def gone_from_the_shelf(work: Path) -> None:
    os.chmod(work / "shelf", 0o755)
    os.chmod(work / "shelf" / "gone", 0o755)
    shutil.rmtree(work / "shelf" / "gone")
    os.chmod(work / "shelf", 0o555)


def test_a_made_folder_that_cannot_be_opened_again_stops_its_item(
    tmp_path: Path,
) -> None:
    refused = PutBack("failed", "Made-up refusal")

    def refusing(inner: Undoer) -> Undoer:
        # The folder's make meets it shut, and opening it again is refused.
        return FailingPutBack(inner, "shelf/gone", refused, after=1)

    undo = undoing(tmp_path, refusing)
    made_and_gone(undo.work)
    undo.command(gone_from_the_shelf)
    undo.saved(undo.plan())
    # As a pass that made the folder, stopped and closed it leaves it.
    os.chmod(undo.work / "shelf", 0o755)
    (undo.work / "shelf" / "gone").mkdir(mode=0o555)
    os.chmod(undo.work / "shelf" / "gone", 0o555)
    os.chmod(undo.work / "shelf", 0o555)
    assert undo.finish() is None
    [own] = [row for row in undo.rows() if row.action.tool == "undo"]
    assert own.result is not None
    # The fake refuses the folder's close too, so it is named left open,
    # though it is shut at its saved mode.
    assert own.result.output == {
        "stopped_at": "shelf/gone",
        "why": "Made-up refusal",
        "put_back": ["shelf/gone"],
        "left_open": ["shelf/gone"],
    }
    assert not (undo.work / "shelf" / "gone" / "a.txt").exists()


def test_a_made_folder_changed_before_it_is_closed_is_not_put_back(
    tmp_path: Path,
) -> None:
    def refusing(inner: Undoer) -> Undoer:
        # The folder's make goes through, and its close meets a change.
        stops = FailingPutBack(inner, "shelf/gone/a.txt", PutBack("failed", "No"))
        return FailingPutBack(stops, "shelf/gone", PutBack("changed_since"), after=1)

    undo = undoing(tmp_path, refusing)
    made_and_gone(undo.work)
    undo.command(gone_from_the_shelf)
    undo.saved(undo.plan())
    assert undo.finish() is None
    [own] = [row for row in undo.rows() if row.action.tool == "undo"]
    assert own.result is not None
    assert own.result.output["put_back"] == []
    assert own.result.output["left_open"] == []


@pytest.mark.parametrize("mode", [0o555, 0o755])
def test_a_folder_made_for_an_item_that_stops_is_given_its_mode(
    mode: int, tmp_path: Path
) -> None:
    # At 0o755 the folder is made at its own mode, so its close is
    # `already`, and it is still named once.
    refused = PutBack("failed", "Made-up refusal")

    def refusing(inner: Undoer) -> Undoer:
        return FailingPutBack(inner, "shelf/gone/a.txt", refused)

    undo = undoing(tmp_path, refusing)
    (undo.work / "shelf" / "gone").mkdir(parents=True)
    (undo.work / "shelf" / "gone" / "a.txt").write_bytes(OLD)
    os.chmod(undo.work / "shelf" / "gone", mode)
    os.chmod(undo.work / "shelf", 0o555)

    def gone(work: Path) -> None:
        os.chmod(work / "shelf", 0o755)
        os.chmod(work / "shelf" / "gone", 0o755)
        shutil.rmtree(work / "shelf" / "gone")
        os.chmod(work / "shelf", 0o555)

    undo.command(gone)
    undo.saved(undo.plan())
    assert undo.finish() is None
    [own] = [row for row in undo.rows() if row.action.tool == "undo"]
    assert own.result is not None
    assert own.result.output == {
        "stopped_at": "shelf/gone/a.txt",
        "why": "Made-up refusal",
        "put_back": ["shelf/gone"],
        "left_open": [],
    }
    assert os.lstat(undo.work / "shelf" / "gone").st_mode & 0o777 == mode
    assert os.lstat(undo.work / "shelf").st_mode & 0o777 == 0o555


def test_a_saved_undo_is_work_a_start_carries_on_until_it_ends(
    tmp_path: Path,
) -> None:
    undo = undoing(tmp_path)
    undo.command(lambda work: (work / "a.txt").write_bytes(NEW))
    undo.saved(undo.plan())
    # As a kill right after your yes leaves it: no row of the undo begun.
    work = run(unfinished_work(undo.loop.log, undo.loop.ledger))
    assert not isinstance(work, Failure)
    assert [open_.session.session_id for open_ in work.sessions] == [SESSION]
    assert undo.finish() is None
    work = run(unfinished_work(undo.loop.log, undo.loop.ledger))
    assert not isinstance(work, Failure)
    assert work.sessions == ()


def test_a_store_failure_stops_the_pass_and_the_next_one_finishes(
    tmp_path: Path,
) -> None:
    down = Failure("unavailable", "none", "The made-up store is down.", "test")
    wrapped: list[FailingPutBack] = []

    def failing(inner: Undoer) -> Undoer:
        wrapped.append(FailingPutBack(inner, "b.txt", down))
        return wrapped[0]

    undo = undoing(tmp_path, failing)
    was = tree(undo.work)
    effect = undo.command(
        lambda work: [(work / name).write_bytes(NEW) for name in ("a.txt", "b.txt")]
    )
    undo.saved(undo.plan())
    assert undo.finish() == down
    assert undo.of_type("effects_undone") == []
    assert undo.row(effect.effect_id).state == "done"
    wrapped[0].after = 10
    assert undo.finish() is None
    assert tree(undo.work) == was
    assert undo.row(effect.effect_id).state == "undone"
    assert len(undo.of_type("effects_undone")) == 1


def test_a_command_that_changed_nothing_is_marked_with_no_write(
    tmp_path: Path,
) -> None:
    undo = undoing(tmp_path)
    lay_out(undo.work)
    effect = undo.command(lambda work: None)
    plan = undo.plan()
    assert plan.items[0].paths == ()
    undo.saved(plan)
    assert undo.finish() is None
    assert undo.row(effect.effect_id).state == "undone"


def test_an_undo_cannot_be_finished_with_no_undoer(tmp_path: Path) -> None:
    undo = undoing(tmp_path)
    undo.command(lambda work: (work / "a.txt").write_bytes(NEW))
    undo.saved(undo.plan())
    view = view_of(undo.events())
    assert not isinstance(view, Failure) and view.pending_undo is not None
    failed = run(finish_undo(SESSION, view, view.pending_undo, undo.loop.deps))
    assert isinstance(failed, Failure) and failed.kind == "needs_user"
    assert [row.action.tool for row in undo.rows()] == ["shell"]
    assert (undo.work / "a.txt").exists()


def test_a_pending_undo_comes_after_routing_and_before_any_run() -> None:
    history = History()
    history.start().answered()
    planned = history.add(
        "undo_planned",
        {
            "plan": to_plain(BlobHandle("b" * 64, 10, PLAN_TYPE)),
            "plan_hash": "b" * 64,
            "answered_by": "you",
        },
    )
    view = view_of(history.events)
    assert not isinstance(view, Failure) and view.pending_undo is not None
    assert view.pending_undo.planned_seq == planned.seq
    waiting = (row(1, inbound("m9", "Next.")),)
    move = next_move(view, waiting, SPEC, {}, AT, NONE_REACHED, frozenset())
    assert move == FinishUndo(view.pending_undo)
    # The first run's message is in the log already, so its row is routed.
    routed = (row(2, inbound("m1")),)
    assert isinstance(
        next_move(view, routed, SPEC, {}, AT, NONE_REACHED, frozenset()), FinishRouting
    )


def test_the_view_has_no_pending_undo_once_its_end_is_saved() -> None:
    history = History()
    history.start().answered()
    handle = to_plain(BlobHandle("b" * 64, 10, PLAN_TYPE))
    planned = history.add(
        "undo_planned", {"plan": handle, "plan_hash": "b" * 64, "answered_by": "you"}
    )
    view = view_of(history.events)
    assert not isinstance(view, Failure) and view.pending_undo is not None
    assert view.pending_undo.planned_seq == planned.seq
    history.add(
        "effects_undone",
        {
            "planned_seq": planned.seq,
            "plan_hash": "b" * 64,
            "undone": [],
            "stopped": [],
            "scope": {"run": 1, "and_later": False, "effect_id": None},
            "left": 0,
        },
    )
    view = view_of(history.events)
    assert not isinstance(view, Failure) and view.pending_undo is None


def test_an_undo_planned_with_no_plan_is_a_broken_log() -> None:
    history = History()
    history.start().answered()
    history.add("undo_planned", {"plan_hash": "b" * 64, "answered_by": "you"})
    broken = view_of(history.events)
    assert isinstance(broken, Failure) and broken.kind == "fatal"


@pytest.mark.parametrize(
    ("scope", "undone", "left", "words"),
    [
        (UndoScope(3, False, None), [7], 0, "run 3. 1 change was put back, and 0 were"),
        (
            UndoScope(3, True, None),
            [7, 8],
            1,
            "run 3 and every run after it. 2 changes",
        ),
        (
            UndoScope(None, False, 7),
            [],
            1,
            "effect 7. 0 changes were put back, and 1 was",
        ),
    ],
)
def test_the_model_is_told_of_an_undo_before_the_next_message(
    scope: UndoScope, undone: list[int], left: int, words: str
) -> None:
    history = History()
    history.start().answered()
    history.add(
        "effects_undone",
        {
            "planned_seq": 5,
            "plan_hash": "b" * 64,
            "undone": undone,
            "stopped": [],
            "scope": to_plain(scope),
            "left": left,
        },
    )
    history.start("Next.", "m2", run_id="run-2")
    messages = rebuild_messages(history.events)
    assert not isinstance(messages, Failure)
    last = messages[-1]
    assert last.role == "user"
    note, said = last.parts
    assert said == TextPart(text="Next.")
    assert isinstance(note, TextPart)
    assert words in note.text
    assert note.text.startswith("Note from the harness, not from the user:")
    assert note.text.endswith("Read a file again before you rely on it.")


def test_the_note_counts_one_and_many() -> None:
    assert undo_note("run 2", 1, 1) == (
        "Note from the harness, not from the user: the user undid run 2. 1 change"
        " was put back, and 1 was left as it is. Read a file again before you rely"
        " on it."
    )
    assert "2 changes were put back, and 3 were left as they are" in undo_note(
        "run 2", 2, 3
    )


def test_the_loop_finishes_a_pending_undo_and_then_has_nothing_to_do(
    tmp_path: Path,
) -> None:
    undo = undoing(tmp_path)
    was = tree(undo.work)
    undo.command(lambda work: (work / "a.txt").write_bytes(NEW))
    undo.saved(undo.plan())
    assert run(run_turn(SESSION, SPEC, undo.deps)) is None
    assert tree(undo.work) == was
    assert undo.events()[-1].type == "effects_undone"


def test_the_loop_finishes_a_pending_undo_before_it_starts_a_run(
    tmp_path: Path,
) -> None:
    model = ModelByRequest(in_order(_says("Done.")))
    undo = undoing(tmp_path, model=model)
    undo.command(lambda work: (work / "a.txt").write_bytes(NEW))
    undo.saved(undo.plan())
    accepted = run(undo.loop.inbox.accept(inbound("m2", "Next.")))
    assert not isinstance(accepted, Failure), accepted
    ended = run(run_turn(SESSION, SPEC, undo.deps))
    assert isinstance(ended, TurnEnd)
    kinds = [event.type for event in undo.events()]
    assert kinds.index("effects_undone") < kinds.index("run_started", 2)
    assert not (undo.work / "a.txt").exists()
    # The model is sent the note in the request itself, before your message.
    [request] = model.requests
    note, said = request.messages[-1].parts
    assert said == TextPart(text="Next.")
    assert note == TextPart(text=undo_note("run 1 and every run after it", 1, 0))


def _says(text: str) -> ScriptedReply:
    return ScriptedReply((TextPart(text=text),), "end")
