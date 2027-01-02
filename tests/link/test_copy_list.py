"""`copy.list`: every copy, newest first, with who holds it and who worked in it."""

import asyncio
import dataclasses
from pathlib import Path

from lamplighter.app.link.coding import MARKS, NOT_READ, copy_list
from lamplighter.app.link.link_coding import Copies
from lamplighter.core.link import copy_of
from lamplighter.ports import Failure, WorkspaceInfo
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal
from tests.link.copies_kit import (
    EARLY,
    FIRST,
    GIT_GONE,
    LATE,
    SECOND,
    THIRD,
    CopiesBench,
    copies_bench,
    failing,
)
from tests.workspace_kit import code_request

ZERO, ONE, TWO, THREE = "0" * 64, "a" * 64, "b" * 64, "c" * 64


def listed(bench: CopiesBench) -> records.CopyListReturns:
    found = asyncio.run(copy_list(bench.context(), records.CopyListParams()))
    assert isinstance(found, records.CopyListReturns), found
    return found


def mark(bench: CopiesBench) -> str:
    async def marked() -> str | Failure:
        return await MARKS["copies"](bench.context())

    found = asyncio.run(marked())
    assert isinstance(found, str), found
    return found


def test_each_copy_comes_newest_first_with_its_holder_and_the_sessions_in_it(
    tmp_path: Path,
) -> None:
    bench = copies_bench(tmp_path)
    bench.make(FIRST, EARLY)
    bench.make(SECOND, LATE)
    bench.worked_in(ZERO, FIRST, began=20)
    bench.worked_in(TWO, FIRST)
    bench.worked_in(ONE, FIRST)
    bench.worked_in(THREE, SECOND)
    bench.holders = {SECOND: THREE}

    found = listed(bench)

    assert [copy.id for copy in found.copies] == [SECOND, FIRST]
    newest, oldest = found.copies
    assert (newest.held_by, newest.sessions) == (THREE, (THREE,))
    # Sessions come in the order they began, and those that began at one
    # time by their ids.
    assert (oldest.held_by, oldest.sessions) == (None, (ONE, TWO, ZERO))
    assert found.holders_known
    assert (oldest.repos, oldest.state, oldest.for_review) == (
        ("shop",),
        "ready",
        False,
    )
    assert (oldest.created_at, oldest.tip) == (EARLY, None)


def test_a_copy_s_marks_and_its_newest_save_are_shown(tmp_path: Path) -> None:
    bench = copies_bench(tmp_path)
    handle = bench.make(FIRST)
    saved = bench.save(handle, {"shop/tax.py": b"RATE = 2\n"})
    asyncio.run(bench.workspace.mark_tainted(FIRST))
    asyncio.run(bench.workspace.mark_kept_here(FIRST, EARLY))

    [copy] = listed(bench).copies

    assert (copy.tip, copy.base) == (saved.commit, handle.base)
    assert (copy.read_outside, copy.kept_here) == (True, True)


def test_holders_not_known_are_said_and_no_copy_shows_one(tmp_path: Path) -> None:
    bench = copies_bench(tmp_path)
    bench.make(FIRST)
    bench.holders = None

    found = listed(bench)

    assert not found.holders_known
    assert [copy.held_by for copy in found.copies] == [None]


def test_a_copy_a_stop_cut_off_comes_last_as_unfinished(tmp_path: Path) -> None:
    bench = copies_bench(tmp_path)
    bench.make(FIRST)
    (tmp_path / "copies" / THIRD).mkdir(parents=True)

    found = listed(bench)

    assert [(copy.id, copy.state) for copy in found.copies] == [
        (FIRST, "ready"),
        (THIRD, "unfinished"),
    ]


def test_with_coding_sessions_off_there_is_no_copy(tmp_path: Path) -> None:
    bench = copies_bench(tmp_path)
    bench.make(FIRST)
    bench.coding_on = False

    assert listed(bench).copies == ()


def test_copies_that_cannot_be_read_are_said_not_ready(tmp_path: Path) -> None:
    bench = copies_bench(tmp_path)
    bench.workspace.workspaces = failing(GIT_GONE)  # type: ignore[method-assign]

    found = asyncio.run(copy_list(bench.context(), records.CopyListParams()))

    assert isinstance(found, Refusal)
    assert found.reason == "not_ready"
    assert found.message.text == NOT_READ.format(message="git is gone.")


def test_the_mark_moves_with_a_new_copy_a_save_or_a_discard(tmp_path: Path) -> None:
    bench = copies_bench(tmp_path)
    handle = bench.make(FIRST)
    marks = [mark(bench)]
    bench.holders = {FIRST: ONE}
    bench.worked_in(ONE, FIRST)
    # Who holds a copy and who worked in it come on the stream as events.
    assert mark(bench) == marks[0]
    bench.make(SECOND)
    marks.append(mark(bench))
    bench.save(handle, {"shop/tax.py": b"RATE = 2\n"})
    marks.append(mark(bench))
    asyncio.run(bench.workspace.discard(SECOND))
    marks.append(mark(bench))

    assert len(set(marks)) == 4
    assert listed(bench).rev == marks[-1]


def test_the_mark_of_copies_that_cannot_be_read_moves_once_they_can(
    tmp_path: Path,
) -> None:
    bench = copies_bench(tmp_path)
    readable = mark(bench)
    working = bench.workspace.workspaces
    bench.workspace.workspaces = failing(GIT_GONE)  # type: ignore[method-assign]
    unread = mark(bench)
    bench.workspace.workspaces = working  # type: ignore[method-assign]

    assert unread != readable
    assert mark(bench) == readable


def test_a_repository_s_runner_files_come_from_its_rules_or_the_first_names(
    tmp_path: Path,
) -> None:
    bench = copies_bench(tmp_path)
    copies = Copies(bench.workspace, {}, {}, {})

    assert copies.runner_files("shop") == (
        "conftest.py",
        "sitecustomize.py",
        "usercustomize.py",
    )


def info_of_a_copy(repo: str) -> WorkspaceInfo:
    review = dataclasses.replace(code_request(job="made-up-job"), mode="review")
    return WorkspaceInfo(
        workspace_id=FIRST,
        repo=repo,
        state="ready",
        base="b" * 40,
        branch_tip=None,
        created_at=EARLY,
        tainted=False,
        kept_here=False,
        job="made-up-job",
        request=review,
    )


def test_a_review_s_copy_and_a_job_s_copy_say_so() -> None:
    info = info_of_a_copy("shop")

    copy = copy_of(info, None, ())

    assert (copy.for_review, copy.job) == (True, "made-up-job")
    assert not copy_of(dataclasses.replace(info, request=None), None, ()).for_review


def test_a_copy_of_several_repositories_names_each_one() -> None:
    copy = copy_of(info_of_a_copy("made-up/api+made-up/site"), None, ())

    assert copy.repos == ("made-up/api", "made-up/site")
