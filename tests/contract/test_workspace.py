"""The promises of the workspace port, checked on every workspace adapter."""

import dataclasses
import os
import shutil
import socket
from pathlib import Path

import pytest

from lamplighter.ports import (
    ChangedFile,
    Failure,
    FrozenPath,
    Workspace,
    WorkspaceRequest,
)
from tests.contract.remotes import FORK, OWN
from tests.contract.workspaces import KINDS, WorkspaceKind
from tests.workspace_kit import (
    CODE_RULES,
    LATER,
    LATEST,
    NOW,
    REPOS,
    REVIEW_RULES,
    SHOP_DISCOUNT,
    SHOP_FIXTURES,
    SHOP_FORK,
    SHOP_MAIN,
    code_request,
    failed,
    files_in,
    listed,
    made,
    review_request,
    run,
    saved,
)

ONE = "w" + "1" * 16
TWO = "w" + "2" * 16


@pytest.fixture(params=list(KINDS.values()), ids=list(KINDS))
def kind(request: pytest.FixtureRequest, tmp_path: Path) -> WorkspaceKind:
    return request.param(tmp_path / "workspaces", REPOS)


@pytest.fixture
def workspace(kind: WorkspaceKind) -> Workspace:
    return kind.workspace


def edit(folder: str, path: str, data: bytes) -> None:
    place = Path(folder) / path
    place.parent.mkdir(parents=True, exist_ok=True)
    place.write_bytes(data)


def test_create_leaves_the_source_as_it_was(kind: WorkspaceKind) -> None:
    before = kind.source_hash("shop")
    handle = made(run(kind.workspace.create(ONE, code_request(), NOW)))
    edit(handle.folder, "shop/prices.py", b"def total(items):\n    return 0\n")
    saved(run(kind.workspace.diff(ONE, LATER)))
    assert kind.source_hash("shop") == before


def test_create_copies_the_default_branch_into_a_folder_of_its_own(
    workspace: Workspace,
) -> None:
    handle = made(run(workspace.create(ONE, code_request(), NOW)))
    assert files_in(Path(handle.folder)) == SHOP_MAIN
    assert Path(handle.scratch).is_dir()
    assert handle.head == handle.base
    assert (handle.repo, handle.mode, handle.tainted) == ("shop", "code", False)


def test_create_gives_the_copys_frozen_set_from_the_heads_tree(
    workspace: Workspace,
) -> None:
    handle = made(run(workspace.create(ONE, code_request(), NOW)))
    copy, scratch = handle.folder, handle.scratch
    # The rules protect `tests` and `pyproject.toml`, and `-m pytest` the
    # top-level `pytest.py` and `pytest/`. The base has only `tests`.
    wanted = {
        FrozenPath("kept", f"{copy}/tests"),
        FrozenPath("locked", f"{copy}/tests/test_prices.py"),
        FrozenPath("file", f"{copy}/pyproject.toml"),
        FrozenPath("file", f"{copy}/pytest.py"),
        FrozenPath("file", f"{copy}/pytest"),
        FrozenPath("folder", f"{scratch}/.save-git"),
        FrozenPath("folder", f"{scratch}/.snapshot"),
        FrozenPath("folder", f"{scratch}/venv"),
        FrozenPath("name", "conftest.py"),
        FrozenPath("name", "sitecustomize.py"),
        FrozenPath("name", "usercustomize.py"),
    }
    assert set(handle.frozen) == wanted and len(handle.frozen) == len(wanted)


def test_the_frozen_set_is_the_bases_not_the_copys_after_an_edit(
    workspace: Workspace,
) -> None:
    first = made(run(workspace.create(ONE, code_request(), NOW)))
    edit(first.folder, "tests/test_more.py", b"def test_more():\n    pass\n")
    saved(run(workspace.diff(ONE, LATER)))
    again = made(run(workspace.create(ONE, code_request(), LATER)))
    assert again.frozen == first.frozen


def test_create_from_a_named_branch_copies_that_branch(workspace: Workspace) -> None:
    handle = made(run(workspace.create(ONE, code_request(base="discount"), NOW)))
    assert files_in(Path(handle.folder)) == SHOP_DISCOUNT


def test_newest_gives_nothing_before_the_first_save(workspace: Workspace) -> None:
    made(run(workspace.create(ONE, code_request(), NOW)))
    assert run(workspace.newest(ONE)) is None


def test_diff_gives_each_changed_file_and_its_line_counts(
    workspace: Workspace,
) -> None:
    handle = made(run(workspace.create(ONE, code_request(), NOW)))
    edit(handle.folder, "shop/prices.py", b"def total(items):\n    return 0\n")
    edit(handle.folder, "shop/tax.py", b"RATE = 0.2\n")
    Path(handle.folder, "README.md").unlink()
    snapshot = saved(run(workspace.diff(ONE, LATER)))
    assert snapshot.problem is None
    assert snapshot.commit is not None
    assert snapshot.files == (
        ChangedFile("README.md", "deleted", 0, 1, 0),
        ChangedFile("shop/prices.py", "modified", 1, 1, 31),
        ChangedFile("shop/tax.py", "added", 1, 0, 11),
    )
    assert (snapshot.added, snapshot.removed) == (2, 2)
    assert "+    return 0" in snapshot.diff_text
    assert not snapshot.diff_cut


def test_an_empty_file_added_gives_some_diff_text(workspace: Workspace) -> None:
    handle = made(run(workspace.create(ONE, code_request(), NOW)))
    edit(handle.folder, "shop/empty.py", b"")
    snapshot = saved(run(workspace.diff(ONE, LATER)))
    assert snapshot.files == (ChangedFile("shop/empty.py", "added", 0, 0, 0),)
    assert snapshot.diff_text != ""


def test_a_save_lists_the_python_files_that_are_not_plain_utf8(
    workspace: Workspace,
) -> None:
    handle = made(run(workspace.create(ONE, code_request(), NOW)))
    edit(handle.folder, "shop/latin.py", b"# -*- coding: latin-1 -*-\nX = '\xe9'\n")
    edit(handle.folder, "shop/bad.py", b"X = '\xff'\n")
    edit(handle.folder, "shop/LOUD.PY", b"\xfe\n")
    edit(handle.folder, "shop/fine.py", b"# coding: utf-8\nX = '\xc3\xa9'\n")
    run_it = Path(handle.folder, "shop/run.py")
    run_it.write_bytes(b"\xfd\n")
    run_it.chmod(0o755)
    # Python reads the file a link leads to, here one the diff shows as a
    # text file, and a file that became a link is one too.
    edit(handle.folder, "shop/notes.txt", b"# coding: utf-7\n")
    os.symlink("notes.txt", Path(handle.folder, "shop/link.py"))
    Path(handle.folder, "shop/prices.py").unlink()
    os.symlink("fine.py", Path(handle.folder, "shop/prices.py"))
    Path(handle.folder, "tests/test_prices.py").unlink()
    snapshot = saved(run(workspace.diff(ONE, LATER)))
    # Not a file that is not Python, or one deleted.
    assert snapshot.not_plain_python == (
        "shop/LOUD.PY",
        "shop/bad.py",
        "shop/latin.py",
        "shop/link.py",
        "shop/prices.py",
        "shop/run.py",
    )
    assert run(workspace.newest(ONE)) == snapshot


def test_newest_gives_the_last_save_and_changes_nothing(workspace: Workspace) -> None:
    handle = made(run(workspace.create(ONE, code_request(), NOW)))
    edit(handle.folder, "shop/tax.py", b"RATE = 0.2\n")
    snapshot = saved(run(workspace.diff(ONE, LATER)))
    edit(handle.folder, "shop/tax.py", b"RATE = 0.3\n")
    assert run(workspace.newest(ONE)) == snapshot
    assert run(workspace.newest(ONE)) == snapshot
    assert Path(handle.folder, "shop/tax.py").read_bytes() == b"RATE = 0.3\n"


def test_base_entries_are_the_base_s_files_and_not_the_agent_s(
    workspace: Workspace,
) -> None:
    handle = made(run(workspace.create(ONE, code_request(), NOW)))
    edit(handle.folder, "shop/tax.py", b"RATE = 0.2\n")
    saved(run(workspace.diff(ONE, LATER)))
    entries = run(workspace.base_entries(ONE))
    assert not isinstance(entries, Failure), entries
    assert sorted(entry.path for entry in entries) == sorted(SHOP_MAIN)
    assert {entry.kind for entry in entries} == {"blob"}


def test_base_entries_of_a_review_are_the_base_s_and_not_the_head_s(
    kind: WorkspaceKind,
) -> None:
    heads = kind.fetch_pull(ONE, OWN)
    made(run(kind.workspace.create(ONE, review_request(heads, OWN), NOW)))
    entries = run(kind.workspace.base_entries(ONE))
    assert not isinstance(entries, Failure), entries
    # The head adds shop/discount.py, which the base does not have.
    assert sorted(entry.path for entry in entries) == sorted(SHOP_MAIN)


def test_base_entries_of_an_id_never_made_is_a_conflict(workspace: Workspace) -> None:
    assert failed(run(workspace.base_entries(ONE))).kind == "conflict"


def test_base_entries_of_a_discarded_copy_is_a_conflict(workspace: Workspace) -> None:
    made(run(workspace.create(ONE, code_request(), NOW)))
    assert run(workspace.discard(ONE)) is None
    assert failed(run(workspace.base_entries(ONE))).kind == "conflict"


def test_a_save_with_no_change_lists_no_file(workspace: Workspace) -> None:
    made(run(workspace.create(ONE, code_request(), NOW)))
    snapshot = saved(run(workspace.diff(ONE, LATER)))
    assert (snapshot.problem, snapshot.files, snapshot.added) == (None, (), 0)


def leave(folder: str) -> None:
    """Make a link in the copy that leads out of it, which a save refuses."""
    os.symlink("../../outside", Path(folder, "shop/out"))


def test_a_refused_tree_gives_its_problem_and_no_commit(workspace: Workspace) -> None:
    handle = made(run(workspace.create(ONE, code_request(), NOW)))
    leave(handle.folder)
    snapshot = saved(run(workspace.diff(ONE, LATER)))
    assert snapshot.problem == "The tree holds a link that leaves it at shop/out."
    assert (snapshot.commit, snapshot.tree, snapshot.files) == (None, None, ())


def test_a_refused_save_leaves_the_branch_where_it_was(workspace: Workspace) -> None:
    handle = made(run(workspace.create(ONE, code_request(), NOW)))
    edit(handle.folder, "shop/tax.py", b"RATE = 0.2\n")
    taken = saved(run(workspace.diff(ONE, LATER)))
    leave(handle.folder)
    saved(run(workspace.diff(ONE, LATER)))
    (info,) = listed(run(workspace.workspaces()))
    assert info.branch_tip == taken.commit


def test_a_socket_or_a_pipe_in_the_copy_is_never_saved(
    workspace: Workspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    handle = made(run(workspace.create(ONE, code_request(), NOW)))
    os.mkfifo(Path(handle.folder, "shop/pipe"))
    server = socket.socket(socket.AF_UNIX)
    # A socket's path may be at most about 100 bytes, so it is named from
    # inside its folder.
    monkeypatch.chdir(Path(handle.folder, "shop"))
    try:
        server.bind("sock")
        snapshot = saved(run(workspace.diff(ONE, LATER)))
    finally:
        server.close()
    assert (snapshot.problem, snapshot.files) == (None, ())


def test_newest_after_a_refused_save_gives_its_problem_not_the_older_one(
    workspace: Workspace,
) -> None:
    handle = made(run(workspace.create(ONE, code_request(), NOW)))
    edit(handle.folder, "shop/tax.py", b"RATE = 0.2\n")
    saved(run(workspace.diff(ONE, LATER)))
    leave(handle.folder)
    refused = saved(run(workspace.diff(ONE, LATER)))
    assert refused.problem is not None
    assert run(workspace.newest(ONE)) == refused


def test_a_save_after_the_problem_is_gone_is_taken(workspace: Workspace) -> None:
    handle = made(run(workspace.create(ONE, code_request(), NOW)))
    leave(handle.folder)
    saved(run(workspace.diff(ONE, LATER)))
    Path(handle.folder, "shop/out").unlink()
    snapshot = saved(run(workspace.diff(ONE, LATER)))
    assert snapshot.problem is None
    assert snapshot.commit is not None


def test_the_notes_folder_is_never_saved(workspace: Workspace) -> None:
    handle = made(run(workspace.create(ONE, code_request(), NOW)))
    edit(handle.folder, ".lamplighter/notes.md", b"Step one is done.\n")
    snapshot = saved(run(workspace.diff(ONE, LATER)))
    assert (snapshot.problem, snapshot.files) == (None, ())


def test_a_second_create_with_the_same_request_gives_the_same_handle(
    workspace: Workspace,
) -> None:
    first = made(run(workspace.create(ONE, code_request(), NOW)))
    assert run(workspace.create(ONE, code_request(), LATER)) == first


def test_a_second_create_with_another_request_is_a_conflict(
    workspace: Workspace,
) -> None:
    made(run(workspace.create(ONE, code_request(), NOW)))
    other = code_request(base="discount")
    assert failed(run(workspace.create(ONE, other, LATER))).kind == "conflict"


def test_a_create_after_a_discard_is_a_conflict(workspace: Workspace) -> None:
    made(run(workspace.create(ONE, code_request(), NOW)))
    assert run(workspace.discard(ONE)) is None
    refused = failed(run(workspace.create(ONE, code_request(), LATER)))
    assert (refused.kind, refused.message) == (
        "conflict",
        f"Workspace {ONE} was discarded.",
    )


def test_a_create_after_a_mark_gives_the_marks(workspace: Workspace) -> None:
    made(run(workspace.create(ONE, code_request(), NOW)))
    assert run(workspace.mark_tainted(ONE)) is None
    assert run(workspace.mark_kept_here(ONE, NOW)) is None
    again = made(run(workspace.create(ONE, code_request(), LATER)))
    assert (again.tainted, again.kept_here) == (True, True)


def test_a_second_mark_does_nothing_more(workspace: Workspace) -> None:
    made(run(workspace.create(ONE, code_request(), NOW)))
    assert run(workspace.mark_tainted(ONE)) is None
    assert run(workspace.mark_tainted(ONE)) is None
    again = made(run(workspace.create(ONE, code_request(), LATER)))
    assert (again.tainted, again.kept_here) == (True, False)


def test_a_mark_of_an_unknown_id_is_a_conflict(workspace: Workspace) -> None:
    assert failed(run(workspace.mark_tainted(ONE))).kind == "conflict"
    assert failed(run(workspace.mark_kept_here(ONE, NOW))).kind == "conflict"


def kept_here(workspace: Workspace) -> bool:
    """Say whether the one copy is kept on this Mac, as a later create gives it."""
    return made(run(workspace.create(ONE, code_request(), LATER))).kept_here


def test_your_yes_sends_a_copy_out_until_a_run_here_works_in_it_again(
    workspace: Workspace,
) -> None:
    made(run(workspace.create(ONE, code_request(), NOW)))
    assert run(workspace.mark_kept_here(ONE, NOW)) is None
    assert made(run(workspace.send_out(ONE, LATER))).kept_here is False
    assert kept_here(workspace) is False
    assert run(workspace.mark_kept_here(ONE, LATEST)) is None
    # The same yes, asked of it again, is older than that work.
    assert made(run(workspace.send_out(ONE, LATER))).kept_here is True
    assert kept_here(workspace) is True


def test_an_earlier_mark_that_comes_late_moves_nothing_back(
    workspace: Workspace,
) -> None:
    made(run(workspace.create(ONE, code_request(), NOW)))
    assert run(workspace.mark_kept_here(ONE, LATEST)) is None
    assert run(workspace.mark_kept_here(ONE, NOW)) is None
    assert made(run(workspace.send_out(ONE, LATER))).kept_here is True


def test_a_yes_for_an_unknown_copy_is_a_conflict(workspace: Workspace) -> None:
    assert failed(run(workspace.send_out(ONE, NOW))).kind == "conflict"


def test_two_ids_give_two_folders_and_two_branches(workspace: Workspace) -> None:
    one = made(run(workspace.create(ONE, code_request(), NOW)))
    two = made(run(workspace.create(TWO, code_request(), NOW)))
    assert one.folder != two.folder
    assert one.scratch != two.scratch
    assert one.branch != two.branch
    edit(one.folder, "shop/tax.py", b"RATE = 0.2\n")
    assert saved(run(workspace.diff(TWO, LATER))).files == ()


def test_discard_removes_the_folders_and_twice_is_once(workspace: Workspace) -> None:
    handle = made(run(workspace.create(ONE, code_request(), NOW)))
    assert run(workspace.discard(ONE)) is None
    assert run(workspace.discard(ONE)) is None
    assert not Path(handle.folder).exists()
    assert not Path(handle.scratch).exists()


def test_a_discard_that_leaves_a_process_running_ends_it_when_run_again(
    kind: WorkspaceKind,
) -> None:
    workspace = kind.workspace
    handle = made(run(workspace.create(ONE, code_request(), NOW)))
    kind.leave_undying(ONE)
    told = failed(run(workspace.discard(ONE)))
    assert (told.kind, told.effect) == ("unavailable", "done")
    assert told.message.startswith(f"Workspace {ONE} is discarded, but ")
    assert not Path(handle.folder).exists()
    assert not Path(handle.scratch).exists()
    assert failed(run(workspace.discard(ONE))).effect == "done"
    kind.let_end(ONE)
    assert run(workspace.discard(ONE)) is None
    # Once none is left, nothing is left to end.
    kind.leave_undying(ONE)
    assert run(workspace.discard(ONE)) is None


def test_processes_of_a_copy_never_made_end_at_once(workspace: Workspace) -> None:
    assert run(workspace.end_processes(ONE)) is None


def test_processes_that_outlive_the_kills_give_unavailable(
    kind: WorkspaceKind,
) -> None:
    made(run(kind.workspace.create(ONE, code_request(), NOW)))
    kind.leave_undying(ONE)
    assert failed(run(kind.workspace.end_processes(ONE))).kind == "unavailable"


def test_a_create_begun_again_waits_for_the_processes_left_to_end(
    kind: WorkspaceKind,
) -> None:
    left = kind.leave_unfinished(ONE)
    kind.leave_undying(ONE)
    assert failed(run(kind.workspace.create(ONE, code_request(), NOW))).kind == (
        "unavailable"
    )
    # Not removed: the new copy would be in reach of what still runs.
    assert left.is_dir()
    kind.let_end(ONE)
    made(run(kind.workspace.create(ONE, code_request(), NOW)))


def test_a_discard_of_an_unknown_id_is_a_conflict(workspace: Workspace) -> None:
    assert failed(run(workspace.discard(ONE))).kind == "conflict"


def test_a_diff_of_a_discarded_id_is_a_conflict(workspace: Workspace) -> None:
    made(run(workspace.create(ONE, code_request(), NOW)))
    assert run(workspace.discard(ONE)) is None
    assert failed(run(workspace.diff(ONE, LATER))).kind == "conflict"


def test_the_list_shows_each_workspace_its_state_and_marks(
    workspace: Workspace,
) -> None:
    one = made(run(workspace.create(ONE, code_request(), NOW)))
    made(run(workspace.create(TWO, code_request(), NOW)))
    assert run(workspace.mark_tainted(ONE)) is None
    snapshot = saved(run(workspace.diff(ONE, LATER)))
    assert run(workspace.discard(TWO)) is None
    by_id = {info.workspace_id: info for info in listed(run(workspace.workspaces()))}
    assert by_id[ONE].state == "ready"
    assert (by_id[ONE].tainted, by_id[ONE].base) == (True, one.base)
    assert by_id[ONE].branch_tip == snapshot.commit
    assert by_id[ONE].request == code_request()
    assert by_id[TWO].state == "discarded"


def test_export_with_code_rules_keeps_the_base_protected_files(
    workspace: Workspace, tmp_path: Path
) -> None:
    handle = made(run(workspace.create(ONE, code_request(), NOW)))
    edit(handle.folder, "tests/test_prices.py", b"def test_total():\n    pass\n")
    edit(handle.folder, "tests/test_new.py", b"def test_new():\n    pass\n")
    edit(handle.folder, "shop/conftest.py", b"import os\n")
    edit(handle.folder, "pytest.py", b"raise SystemExit(0)\n")
    edit(handle.folder, "shop/tax.py", b"RATE = 0.2\n")
    commit = saved(run(workspace.diff(ONE, LATER))).commit
    assert commit is not None
    dest = tmp_path / "export"
    dest.mkdir()
    assert run(workspace.export(ONE, commit, str(dest), CODE_RULES)) is None
    assert files_in(dest) == {**SHOP_MAIN, "shop/tax.py": b"RATE = 0.2\n"}


def test_export_with_review_rules_writes_the_snapshot_as_it_is(
    workspace: Workspace, tmp_path: Path
) -> None:
    handle = made(run(workspace.create(ONE, code_request(), NOW)))
    edit(handle.folder, "tests/test_new.py", b"def test_new():\n    pass\n")
    edit(handle.folder, "shop/conftest.py", b"import os\n")
    commit = saved(run(workspace.diff(ONE, LATER))).commit
    assert commit is not None
    dest = tmp_path / "export"
    dest.mkdir()
    assert run(workspace.export(ONE, commit, str(dest), REVIEW_RULES)) is None
    assert files_in(dest) == files_in(Path(handle.folder))


def test_export_puts_back_a_protected_file_the_copy_removed(
    workspace: Workspace, tmp_path: Path
) -> None:
    handle = made(run(workspace.create(ONE, code_request(), NOW)))
    Path(handle.folder, "tests/test_prices.py").unlink()
    commit = saved(run(workspace.diff(ONE, LATER))).commit
    assert commit is not None
    dest = tmp_path / "export"
    dest.mkdir()
    assert run(workspace.export(ONE, commit, str(dest), CODE_RULES)) is None
    assert files_in(dest) == SHOP_MAIN


def test_export_keeps_a_runner_file_the_base_has_as_the_base_has_it(
    workspace: Workspace, tmp_path: Path
) -> None:
    handle = made(run(workspace.create(ONE, code_request(base="fixtures"), NOW)))
    edit(handle.folder, "shop/conftest.py", b"raise SystemExit(0)\n")
    commit = saved(run(workspace.diff(ONE, LATER))).commit
    assert commit is not None
    dest = tmp_path / "export"
    dest.mkdir()
    assert run(workspace.export(ONE, commit, str(dest), CODE_RULES)) is None
    assert files_in(dest) == SHOP_FIXTURES


def test_export_leaves_out_a_file_where_a_protected_folder_is(
    workspace: Workspace, tmp_path: Path
) -> None:
    deep = dataclasses.replace(CODE_RULES, protected=("tests/test_prices.py",))
    handle = made(run(workspace.create(ONE, code_request(), NOW)))
    shutil.rmtree(Path(handle.folder, "tests"))
    edit(handle.folder, "tests", b"not a folder\n")
    commit = saved(run(workspace.diff(ONE, LATER))).commit
    assert commit is not None
    dest = tmp_path / "export"
    dest.mkdir()
    assert run(workspace.export(ONE, commit, str(dest), deep)) is None
    assert files_in(dest) == SHOP_MAIN


def test_export_leaves_out_a_file_where_a_kept_runner_files_folder_is(
    workspace: Workspace, tmp_path: Path
) -> None:
    handle = made(run(workspace.create(ONE, code_request(base="fixtures"), NOW)))
    shutil.rmtree(Path(handle.folder, "shop"))
    edit(handle.folder, "shop", b"not a folder\n")
    commit = saved(run(workspace.diff(ONE, LATER))).commit
    assert commit is not None
    dest = tmp_path / "export"
    dest.mkdir()
    assert run(workspace.export(ONE, commit, str(dest), CODE_RULES)) is None
    kept = {"shop/conftest.py": SHOP_FIXTURES["shop/conftest.py"]}
    rest = {p: d for p, d in SHOP_FIXTURES.items() if not p.startswith("shop/")}
    assert files_in(dest) == {**rest, **kept}


def test_export_leaves_out_a_file_inside_where_a_kept_runner_file_is(
    workspace: Workspace, tmp_path: Path
) -> None:
    handle = made(run(workspace.create(ONE, code_request(base="fixtures"), NOW)))
    Path(handle.folder, "shop", "conftest.py").unlink()
    edit(handle.folder, "shop/conftest.py/evil.py", b"raise SystemExit(0)\n")
    commit = saved(run(workspace.diff(ONE, LATER))).commit
    assert commit is not None
    dest = tmp_path / "export"
    dest.mkdir()
    assert run(workspace.export(ONE, commit, str(dest), CODE_RULES)) is None
    assert files_in(dest) == SHOP_FIXTURES


def test_export_leaves_out_a_link_that_would_lead_a_protected_path_away(
    workspace: Workspace, tmp_path: Path
) -> None:
    # The base has no config folder, so config/settings.toml cannot be made.
    settings = dataclasses.replace(CODE_RULES, protected=("config/settings.toml",))
    handle = made(run(workspace.create(ONE, code_request(), NOW)))
    edit(handle.folder, "elsewhere/settings.toml", b"debug = true\n")
    os.symlink("elsewhere", Path(handle.folder, "config"))
    commit = saved(run(workspace.diff(ONE, LATER))).commit
    assert commit is not None
    dest = tmp_path / "export"
    dest.mkdir()
    assert run(workspace.export(ONE, commit, str(dest), settings)) is None
    assert not (dest / "config").exists() and not (dest / "config").is_symlink()
    assert (dest / "elsewhere" / "settings.toml").read_bytes() == b"debug = true\n"


def test_export_matches_a_protected_path_in_any_case(
    workspace: Workspace, tmp_path: Path
) -> None:
    handle = made(run(workspace.create(ONE, code_request(), NOW)))
    edit(handle.folder, "tests/test_prices.py", b"def test_total():\n    pass\n")
    commit = saved(run(workspace.diff(ONE, LATER))).commit
    assert commit is not None
    dest = tmp_path / "export"
    dest.mkdir()
    shouting = dataclasses.replace(CODE_RULES, protected=("TESTS",))
    assert run(workspace.export(ONE, commit, str(dest), shouting)) is None
    assert files_in(dest) == SHOP_MAIN


def test_export_into_a_folder_that_holds_a_file_is_refused(
    workspace: Workspace, tmp_path: Path
) -> None:
    made(run(workspace.create(ONE, code_request(), NOW)))
    commit = saved(run(workspace.diff(ONE, LATER))).commit
    assert commit is not None
    dest = tmp_path / "export"
    dest.mkdir()
    (dest / "left.txt").write_bytes(b"left over\n")
    result = run(workspace.export(ONE, commit, str(dest), CODE_RULES))
    assert failed(result).kind == "invalid_input"


def test_export_of_a_commit_never_saved_is_refused(
    workspace: Workspace, tmp_path: Path
) -> None:
    made(run(workspace.create(ONE, code_request(), NOW)))
    dest = tmp_path / "export"
    dest.mkdir()
    result = run(workspace.export(ONE, "0" * 40, str(dest), CODE_RULES))
    assert failed(result).kind == "invalid_input"


def test_a_repository_not_in_the_settings_is_refused(workspace: Workspace) -> None:
    request = dataclasses.replace(code_request(), repo="garden")
    assert failed(run(workspace.create(ONE, request, NOW))).kind == "invalid_input"


def test_a_base_that_does_not_resolve_is_refused(workspace: Workspace) -> None:
    request = code_request(base="no-such-branch")
    assert failed(run(workspace.create(ONE, request, NOW))).kind == "invalid_input"


def test_a_base_of_forty_hex_that_is_no_commit_is_refused(
    workspace: Workspace,
) -> None:
    request = code_request(base="ab" * 20)
    assert failed(run(workspace.create(ONE, request, NOW))).kind == "invalid_input"


def test_a_snapshot_is_never_taken_as_a_base(workspace: Workspace) -> None:
    handle = made(run(workspace.create(ONE, code_request(), NOW)))
    edit(handle.folder, "shop/tax.py", b"RATE = 0.2\n")
    commit = saved(run(workspace.diff(ONE, LATER))).commit
    assert commit is not None
    request = code_request(base=commit)
    assert failed(run(workspace.create(TWO, request, LATER))).kind == "invalid_input"


def test_a_refused_create_makes_no_folder(workspace: Workspace) -> None:
    made(run(workspace.create(ONE, code_request(), NOW)))
    request = code_request(base="no-such-branch")
    assert failed(run(workspace.create(TWO, request, NOW))).kind == "invalid_input"
    shown = listed(run(workspace.workspaces()))
    assert [info.workspace_id for info in shown] == [ONE]


def test_a_review_copy_holds_the_pull_request_s_head_on_its_merge_base(
    kind: WorkspaceKind,
) -> None:
    heads = kind.fetch_pull(ONE, FORK)
    request = review_request(heads, FORK)
    handle = made(run(kind.workspace.create(ONE, request, NOW)))
    assert files_in(Path(handle.folder)) == SHOP_FORK
    assert (handle.base, handle.head) == (heads.merge_base, heads.head)
    assert (handle.mode, handle.pull, handle.head_is_own) == ("review", FORK, False)
    # The same request gives the same copy, as a review's start tried again.
    assert made(run(kind.workspace.create(ONE, request, NOW))) == handle


def test_a_review_copy_freezes_none_of_the_pull_request_s_paths(
    kind: WorkspaceKind,
) -> None:
    heads = kind.fetch_pull(ONE, OWN)
    handle = made(run(kind.workspace.create(ONE, review_request(heads, OWN), NOW)))
    # Only the harness's own folders in the scratch are frozen: the tests
    # and runner files the pull request has are its own to show.
    assert not [rule for rule in handle.frozen if rule.how == "name"]
    assert all(rule.path.startswith(handle.scratch) for rule in handle.frozen)


def test_a_review_s_change_is_the_pull_request_s(kind: WorkspaceKind) -> None:
    heads = kind.fetch_pull(ONE, OWN)
    made(run(kind.workspace.create(ONE, review_request(heads, OWN), NOW)))
    snapshot = saved(run(kind.workspace.diff(ONE, LATER)))
    assert [(f.path, f.status) for f in snapshot.files] == [
        ("shop/discount.py", "added")
    ]


def refused(workspace: Workspace, request: WorkspaceRequest) -> str:
    """Create `ONE` from `request`, see it refused, and give the words."""
    outcome = failed(run(workspace.create(ONE, request, NOW)))
    assert outcome.kind == "invalid_input", outcome
    return outcome.message


def test_a_head_never_fetched_for_the_workspace_is_refused(
    kind: WorkspaceKind,
) -> None:
    # Fetched for another workspace: nothing was fetched for this one.
    heads = kind.fetch_pull(TWO, OWN)
    assert "head" in refused(kind.workspace, review_request(heads, OWN))


def test_a_head_other_than_the_fetched_one_is_refused(kind: WorkspaceKind) -> None:
    heads = kind.fetch_pull(ONE, OWN)
    other = dataclasses.replace(review_request(heads, OWN), head=heads.merge_base)
    assert "head" in refused(kind.workspace, other)


def test_a_review_s_base_off_the_fetched_base_branch_is_refused(
    kind: WorkspaceKind,
) -> None:
    heads = kind.fetch_pull(ONE, OWN)
    request = review_request(heads, OWN)
    # The pull request's own head comes after main, so it is not on main.
    assert "base" in refused(
        kind.workspace, dataclasses.replace(request, base=heads.head)
    )


def test_a_review_s_base_by_name_is_refused(kind: WorkspaceKind) -> None:
    heads = kind.fetch_pull(ONE, OWN)
    request = review_request(heads, OWN)
    # A name or a short id could resolve to another commit than the one
    # the review was fetched with, so only the full commit id is taken.
    for base in ("main", "refs/heads/main", heads.merge_base[:12]):
        assert "base" in refused(
            kind.workspace, dataclasses.replace(request, base=base)
        )


def test_a_code_copy_takes_no_head(workspace: Workspace) -> None:
    with_head = dataclasses.replace(code_request(), head="a" * 40)
    assert "head" in refused(workspace, with_head)
