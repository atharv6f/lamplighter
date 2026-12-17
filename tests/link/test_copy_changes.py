"""`copy.changes`: a copy's newest save against its base, each path and the diff."""

import asyncio
from pathlib import Path

from lamplighter.app.link.coding import (
    CODING_OFF,
    DISCARDED,
    NO_COPY,
    NO_SAVE,
    NOT_READ,
    SAVE_REFUSED,
    SAVE_UNREAD,
    UNFINISHED,
    copy_changes,
)
from lamplighter.ports import BlobHandle, Failure
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import TEXT_CHARS, Refusal
from tests.link.copies_kit import (
    FIRST,
    GIT_GONE,
    SECOND,
    THIRD,
    CopiesBench,
    copies_bench,
    failing,
)

ONE = "a" * 64


def asked(
    bench: CopiesBench, workspace: str = FIRST
) -> records.CopyChangesReturns | Refusal | Failure:
    params = records.CopyChangesParams(workspace=workspace)
    return asyncio.run(copy_changes(bench.context(), params))


def changes(bench: CopiesBench, workspace: str = FIRST) -> records.CopyChangesReturns:
    found = asyncio.run(
        copy_changes(bench.context(), records.CopyChangesParams(workspace=workspace))
    )
    assert isinstance(found, records.CopyChangesReturns), found
    return found


def refused(bench: CopiesBench, workspace: str = FIRST) -> Refusal:
    found = asyncio.run(
        copy_changes(bench.context(), records.CopyChangesParams(workspace=workspace))
    )
    assert isinstance(found, Refusal), found
    return found


def test_each_changed_path_comes_with_its_lines_and_what_it_can_do(
    tmp_path: Path,
) -> None:
    bench = copies_bench(tmp_path)
    handle = bench.make(FIRST)
    bench.worked_in(ONE, FIRST)
    saved = bench.save(
        handle,
        {
            "shop/tax.py": b"RATE = 2\n",
            "shop/conftest.py": b"import os\n",
            ".github/workflows/ship.yml": b"on: push\n",
            ".gitattributes": b"*.py linguist-generated\n",
        },
    )
    (Path(handle.folder) / "README.md").unlink()
    saved = bench.save(handle, {})

    found = changes(bench)

    assert found.commit == saved.commit
    assert (found.copy.id, found.copy.tip, found.copy.sessions) == (
        FIRST,
        saved.commit,
        (ONE,),
    )
    by_path = {file.path: file for file in found.files}
    assert set(by_path) == {file.path for file in saved.files}
    tax = by_path["shop/tax.py"]
    assert (tax.status, tax.added, tax.removed, tax.bytes) == ("added", 1, 0, 9)
    assert by_path["README.md"].status == "deleted"
    shown = {path: (f.can_run_code, f.changes_how_shown) for path, f in by_path.items()}
    assert shown == {
        "shop/tax.py": (False, False),
        "README.md": (False, False),
        "shop/conftest.py": (True, False),
        ".github/workflows/ship.yml": (True, False),
        ".gitattributes": (False, True),
    }
    assert (found.added, found.removed) == (saved.added, saved.removed)
    assert found.text.text == saved.diff_text
    assert (found.text.source, found.text.cut, found.problem) == ("model", False, None)


def test_the_change_of_a_copy_outside_text_wrote_in_is_marked_as_outside(
    tmp_path: Path,
) -> None:
    bench = copies_bench(tmp_path)
    handle = bench.make(FIRST)
    bench.save(handle, {"shop/tax.py": "RATE = 2\u200b\n".encode()})
    asyncio.run(bench.workspace.mark_tainted(FIRST))

    text = changes(bench).text

    assert text.source == "outside"
    assert "ZERO WIDTH SPACE" in {unseen.name for unseen in text.unseen}


def test_a_long_diff_is_cut_and_its_whole_named_by_the_save_s_blob(
    tmp_path: Path,
) -> None:
    bench = copies_bench(tmp_path)
    handle = bench.make(FIRST)
    saved = bench.save(handle, {"shop/long.py": b"x = 1\n" * (TEXT_CHARS // 3)})
    whole = saved.diff_text.encode("utf-8")
    # As the save step keeps each save's diff.
    kept = asyncio.run(bench.blobs.put(whole, "text/x-diff; charset=utf-8"))
    assert isinstance(kept, BlobHandle), kept

    text = changes(bench).text

    assert (text.cut, len(text.text)) == (True, TEXT_CHARS)
    assert text.whole == records.BlobRef(id=kept.sha256, bytes=len(whole))
    assert list(bench.blobs.by_hash) == [kept.sha256]


def test_a_long_diff_whose_blob_is_gone_is_cut_with_no_whole(tmp_path: Path) -> None:
    bench = copies_bench(tmp_path)
    handle = bench.make(FIRST)
    bench.save(handle, {"shop/long.py": b"x = 1\n" * (TEXT_CHARS // 3)})

    text = changes(bench).text

    assert (text.cut, len(text.text), text.whole) == (True, TEXT_CHARS, None)
    # A read saves no blob of its own.
    assert bench.blobs.by_hash == {}


def test_a_copy_with_no_save_yet_says_its_change_is_not_known(tmp_path: Path) -> None:
    bench = copies_bench(tmp_path)
    bench.make(FIRST)

    found = changes(bench)

    assert (found.commit, found.files, found.text.text) == (None, (), "")
    assert found.problem is not None
    assert (found.problem.text, found.problem.source) == (NO_SAVE, "harness")


def test_a_refused_save_says_why_in_the_copy_s_words(tmp_path: Path) -> None:
    bench = copies_bench(tmp_path)
    handle = bench.make(FIRST)
    Path(handle.folder, "shop", "link").symlink_to("/etc/hosts")
    asyncio.run(bench.workspace.diff(FIRST, "2026-12-01T11:00:00.000Z"))
    newest = asyncio.run(bench.workspace.newest(FIRST))
    assert newest is not None and not isinstance(newest, Failure)
    assert newest.problem is not None

    found = changes(bench)

    assert (found.commit, found.files) == (None, ())
    assert found.problem is not None
    said = SAVE_REFUSED.format(problem=newest.problem)
    assert (found.problem.text, found.problem.source) == (said, "model")


def test_a_save_that_cannot_be_read_says_so_as_the_change_s_problem(
    tmp_path: Path,
) -> None:
    bench = copies_bench(tmp_path)
    bench.make(FIRST)
    bench.workspace.newest = failing(GIT_GONE)  # type: ignore[method-assign]

    found = changes(bench)

    assert found.problem is not None
    said = SAVE_UNREAD.format(message="git is gone.")
    assert (found.problem.text, found.problem.source) == (said, "model")


def test_a_discarded_or_unfinished_copy_has_no_change(tmp_path: Path) -> None:
    bench = copies_bench(tmp_path)
    handle = bench.make(FIRST)
    bench.save(handle, {"shop/tax.py": b"RATE = 2\n"})
    asyncio.run(bench.workspace.discard(FIRST))
    (tmp_path / "copies" / THIRD).mkdir(parents=True)

    discarded, unfinished = changes(bench, FIRST), changes(bench, THIRD)

    assert (discarded.copy.state, discarded.files) == ("discarded", ())
    assert discarded.problem is not None and discarded.problem.text == DISCARDED
    assert unfinished.copy.state == "unfinished"
    assert unfinished.problem is not None and unfinished.problem.text == UNFINISHED


def test_the_copy_s_holder_is_given_with_its_change(tmp_path: Path) -> None:
    bench = copies_bench(tmp_path)
    bench.make(FIRST)
    bench.holders = {FIRST: ONE}

    assert changes(bench).copy.held_by == ONE


def test_an_id_that_names_no_copy_finds_nothing(tmp_path: Path) -> None:
    bench = copies_bench(tmp_path)
    bench.make(FIRST)

    for workspace in (SECOND, "not an id/.."):
        found = refused(bench, workspace)
        assert (found.reason, found.message.text) == ("no_such", NO_COPY)


def test_an_id_that_breaks_the_rule_is_never_looked_for(tmp_path: Path) -> None:
    bench = copies_bench(tmp_path)
    bench.workspace.workspaces = failing(GIT_GONE)  # type: ignore[method-assign]

    found = refused(bench, "not an id/..")

    assert (found.reason, found.message.text) == ("no_such", NO_COPY)


def test_with_coding_sessions_off_no_copy_is_found(tmp_path: Path) -> None:
    bench = copies_bench(tmp_path)
    bench.make(FIRST)
    bench.coding_on = False

    found = refused(bench)

    assert (found.reason, found.message.text) == ("no_such", CODING_OFF)


def test_copies_that_cannot_be_read_are_said_not_ready(tmp_path: Path) -> None:
    bench = copies_bench(tmp_path)
    bench.make(FIRST)
    bench.workspace.workspaces = failing(GIT_GONE)  # type: ignore[method-assign]

    found = refused(bench)

    assert found.reason == "not_ready"
    assert found.message.text == NOT_READ.format(message="git is gone.")
