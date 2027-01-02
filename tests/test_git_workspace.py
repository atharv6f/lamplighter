"""The git workspace against a hostile copy: what the agent writes changes nothing.

The copy's commands run behind a stand-in wall that runs them as they
are and lets a test act after each one, as a process the agent left
running could.
"""

import fcntl
import json
import os
import shutil
import stat
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest

from lamplighter.adapters import FakeWallProcesses, SystemClock
from lamplighter.adapters.git_workspace import GitRepo, GitWorkspace, workspace
from lamplighter.ports import (
    MOST_FROZEN,
    Command,
    CopyWall,
    ExecResult,
    Failure,
    JsonObject,
    Snapshot,
    TestRules,
    WallProcesses,
)
from tests.contract.made_up_git import MADE_UP
from tests.contract.workspaces import GIT, UV, made_up_source
from tests.direct_executor import DirectExecutor
from tests.github_sign_in import no_fetch
from tests.workspace_kit import (
    CODE_RULES,
    LATER,
    NOW,
    REVIEW_RULES,
    SHOP,
    SHOP_MAIN,
    code_request,
    failed,
    files_in,
    listed,
    made,
    run,
    saved,
)

ONE = "w" + "1" * 16
TWO = "w" + "2" * 16
PATH = os.environ.get("PATH", "/usr/bin:/bin")


class AfterEachCommand:
    """A wall with no wall that calls `after` once each command has ended."""

    def __init__(self, wall: CopyWall, after: Callable[[CopyWall], None]) -> None:
        self._inner = DirectExecutor(Path(wall.work), SystemClock())
        self._wall = wall
        self._after = after
        self.on_kill: Callable[[], None] = lambda: None

    async def run(self, command: Command) -> ExecResult | Failure:
        ended = await self._inner.run(command)
        self._after(self._wall)
        return ended

    def wall(self) -> JsonObject:
        return {"adapter": "after_each_command"}

    def kill_all(self) -> None:
        self.on_kill()
        self._inner.kill_all()


class Shop:
    """One made-up shop repository, a workspace over it, and its walls."""

    def __init__(self, tmp_path: Path) -> None:
        self.source = tmp_path / "sources" / "shop"
        made_up_source(self.source, SHOP)
        self.root = tmp_path / "workspaces"
        self.walls: list[CopyWall] = []
        self.made_walls: list[AfterEachCommand] = []
        self.after: Callable[[CopyWall], None] = lambda _: None
        repo = GitRepo("shop", str(self.source), "main", CODE_RULES)
        self.processes: WallProcesses = FakeWallProcesses()
        self.workspace = GitWorkspace(
            str(self.root),
            {"shop": repo},
            GIT,
            UV,
            PATH,
            self._wall,
            self.processes,
            no_fetch,
        )

    def reopened(self, rules: TestRules) -> GitWorkspace:
        """Give a workspace on the same root, as after a restart, under `rules`."""
        repo = GitRepo("shop", str(self.source), "main", rules)
        return GitWorkspace(
            str(self.root),
            {"shop": repo},
            GIT,
            UV,
            PATH,
            self._wall,
            self.processes,
            no_fetch,
        )

    def _wall(self, wall: CopyWall) -> AfterEachCommand:
        self.walls.append(wall)
        self.made_walls.append(AfterEachCommand(wall, lambda w: self.after(w)))
        return self.made_walls[-1]

    def stage(self, *args: str) -> str:
        done = subprocess.run(
            [GIT, f"--git-dir={self.root / 'repos' / 'shop.git'}", *args],
            capture_output=True,
            check=True,
        )
        return done.stdout.decode().strip()

    def tip(self) -> str | None:
        (info,) = listed(run(self.workspace.workspaces()))
        return info.branch_tip


@pytest.fixture
def shop(tmp_path: Path) -> Shop:
    return Shop(tmp_path)


def copy_git(folder: str, *args: str) -> None:
    env = {"PATH": PATH, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null"}
    subprocess.run([GIT, *args], cwd=folder, env=env, check=True, capture_output=True)


def edit(folder: str, path: str, data: bytes) -> None:
    place = Path(folder) / path
    place.parent.mkdir(parents=True, exist_ok=True)
    place.write_bytes(data)


def program(tmp_path: Path, name: str) -> tuple[str, Path]:
    """Make a program that leaves a file when it runs, and give both paths."""
    ran = tmp_path / f"{name}-ran"
    made = tmp_path / name
    made.write_text(f"#!/bin/sh\ntouch {ran}\ncat\n")
    made.chmod(0o755)
    return str(made), ran


# The copy's own .git is the agent's, and changes nothing that is saved.


def test_the_copys_git_config_runs_none_of_its_programs(
    shop: Shop, tmp_path: Path
) -> None:
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    ran: list[Path] = []
    for key in ("core.fsmonitor", "diff.external", "filter.shout.clean"):
        path, left = program(tmp_path, key.replace(".", "-"))
        copy_git(handle.folder, "config", key, path)
        ran.append(left)
    copy_git(handle.folder, "config", "diff.shout.textconv", program(tmp_path, "t")[0])
    hooks = Path(handle.folder, ".git", "hooks")
    hooks.mkdir(exist_ok=True)
    for hook in ("pre-commit", "post-index-change", "reference-transaction"):
        path, left = program(tmp_path, hook)
        (hooks / hook).symlink_to(path)
        ran.append(left)
    edit(handle.folder, ".git/info/attributes", b"* filter=shout diff=shout\n")
    edit(handle.folder, "shop/tax.py", b"RATE = 0.2\n")
    snapshot = saved(run(shop.workspace.diff(ONE, LATER)))
    assert snapshot.problem is None and snapshot.commit is not None
    dest = tmp_path / "export"
    dest.mkdir()
    assert (
        run(shop.workspace.export(ONE, snapshot.commit, str(dest), CODE_RULES)) is None
    )
    assert [left for left in ran if left.exists()] == []
    assert (dest / "shop" / "tax.py").read_bytes() == b"RATE = 0.2\n"


def test_a_commondir_that_points_at_a_filter_changes_nothing_saved(
    shop: Shop, tmp_path: Path
) -> None:
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    other = tmp_path / "other"
    other.mkdir()
    (other / "config").write_text('[filter "shout"]\n\tclean = tr a-z A-Z\n')
    edit(handle.folder, ".git/commondir", str(other).encode() + b"\n")
    edit(handle.folder, ".gitattributes", b"*.py filter=shout\n")
    edit(handle.folder, "shop/tax.py", b"rate = 0.2\n")
    snapshot = saved(run(shop.workspace.diff(ONE, LATER)))
    assert snapshot.commit is not None
    assert shop.stage("show", f"{snapshot.commit}:shop/tax.py") == "rate = 0.2"


def test_attributes_in_the_tree_change_neither_the_diff_nor_the_export(
    shop: Shop, tmp_path: Path
) -> None:
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    edit(
        handle.folder,
        ".gitattributes",
        b"*.py -diff export-ignore text eol=crlf\n",
    )
    # With the attribute read, git would store this file's line end as LF.
    edit(handle.folder, "shop/tax.py", b"RATE = 0.2\r\n")
    snapshot = saved(run(shop.workspace.diff(ONE, LATER)))
    assert snapshot.commit is not None
    assert "+RATE = 0.2" in snapshot.diff_text
    blob = subprocess.run(
        [
            GIT,
            f"--git-dir={shop.root / 'repos' / 'shop.git'}",
            "cat-file",
            "blob",
            f"{snapshot.commit}:shop/tax.py",
        ],
        capture_output=True,
        check=True,
    ).stdout
    assert blob == b"RATE = 0.2\r\n"
    dest = tmp_path / "export"
    dest.mkdir()
    assert (
        run(shop.workspace.export(ONE, snapshot.commit, str(dest), REVIEW_RULES))
        is None
    )
    assert (dest / "shop" / "tax.py").read_bytes() == b"RATE = 0.2\r\n"


def test_the_save_never_writes_in_the_copys_git_folder(shop: Shop) -> None:
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    before = files_of(Path(handle.folder, ".git"))
    edit(handle.folder, "shop/tax.py", b"RATE = 0.2\n")
    saved(run(shop.workspace.diff(ONE, LATER)))
    assert files_of(Path(handle.folder, ".git")) == before


def test_a_copy_with_no_git_folder_of_its_own_still_saves(shop: Shop) -> None:
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    shutil.rmtree(Path(handle.folder, ".git"))
    edit(handle.folder, "shop/tax.py", b"RATE = 0.2\n")
    snapshot = saved(run(shop.workspace.diff(ONE, LATER)))
    assert snapshot.problem is None
    assert [f.path for f in snapshot.files] == ["shop/tax.py"]


def test_only_the_copys_own_ignore_files_leave_a_file_out(shop: Shop) -> None:
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    edit(handle.folder, ".gitignore", b"build/\n")
    edit(handle.folder, "build/out.txt", b"made by a build\n")
    # The agent's HOME is in the scratch: its ignore file hides nothing.
    edit(handle.scratch, "home/.config/git/ignore", b"*.py\n")
    edit(handle.folder, "shop/tax.py", b"RATE = 0.2\n")
    snapshot = saved(run(shop.workspace.diff(ONE, LATER)))
    assert [f.path for f in snapshot.files] == [".gitignore", "shop/tax.py"]


def files_of(folder: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(folder)): p.read_bytes()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


# Trees the tree check refuses: the branch never moves to one.


def pair_of_links(folder: str) -> None:
    os.symlink(".", f"{folder}/d")
    os.symlink("d/..", f"{folder}/e")


def two_names(folder: str) -> None:
    edit(folder, "readme.md", b"another readme\n")


def _folds_case() -> bool:
    # A Mac's disk folds case: a write to readme.md lands in README.md, so
    # a copy there can never hold the two names. The tests' folders are
    # made under the system's temporary folder.
    with tempfile.TemporaryDirectory() as folder:
        Path(folder, "a").touch()
        return Path(folder, "A").exists()


FOLDS_CASE = _folds_case()


def absolute_link(folder: str) -> None:
    os.symlink("/etc/hosts", f"{folder}/hosts")


@pytest.mark.parametrize(
    ("make", "problem"),
    [
        (pair_of_links, "The tree holds a link that leaves it at e."),
        pytest.param(
            two_names,
            "The tree holds two names for one file on a Mac: README.md and readme.md.",
            marks=pytest.mark.skipif(
                FOLDS_CASE, reason="this disk cannot hold two names for one file"
            ),
        ),
        (absolute_link, "The tree holds a link that leaves it at hosts."),
    ],
    ids=["pair_of_links", "two_names", "absolute_link"],
)
def test_a_refused_tree_leaves_the_branch_and_keeps_the_commit_aside(
    shop: Shop, make: Callable[[str], None], problem: str
) -> None:
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    edit(handle.folder, "shop/tax.py", b"RATE = 0.2\n")
    taken = saved(run(shop.workspace.diff(ONE, LATER)))
    make(handle.folder)
    refused = saved(run(shop.workspace.diff(ONE, LATER)))
    assert refused.problem == problem
    assert shop.tip() == taken.commit
    assert shop.stage("rev-parse", f"refs/lamplighter/refused/{ONE}") != taken.commit


@pytest.mark.skipif(not FOLDS_CASE, reason="this disk keeps two names apart")
def test_on_a_disk_that_folds_case_a_second_name_writes_the_first(shop: Shop) -> None:
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    two_names(handle.folder)
    snapshot = saved(run(shop.workspace.diff(ONE, LATER)))
    assert snapshot.problem is None
    assert [f.path for f in snapshot.files] == ["README.md"]


def test_a_nested_repository_is_refused(shop: Shop) -> None:
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    inner = Path(handle.folder, "vendor")
    inner.mkdir()
    copy_git(str(inner), "init", "-q")
    edit(str(inner), "lib.py", b"X = 1\n")
    copy_git(str(inner), "add", "lib.py")
    copy_git(
        str(inner),
        "-c",
        "user.name=a",
        "-c",
        "user.email=a@b.invalid",
        "commit",
        "-q",
        "-m",
        "inner",
    )
    refused = saved(run(shop.workspace.diff(ONE, LATER)))
    assert refused.problem == "The tree holds a nested repository at vendor."
    assert shop.tip() is None


# What a process left in the scratch after the save: the harness trusts none of it.


_CRAFT_ENV = {
    "PATH": PATH,
    "GIT_AUTHOR_NAME": "Sam Example",
    "GIT_AUTHOR_EMAIL": "sam@example.invalid",
    "GIT_COMMITTER_NAME": "Sam Example",
    "GIT_COMMITTER_EMAIL": "sam@example.invalid",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_NOSYSTEM": "1",
}


def craft(shop: Shop, *args: str, given: bytes = b"") -> bytes:
    """Run git in a repository of the test's own, beside the stage."""
    return subprocess.run(
        [GIT, f"--git-dir={shop.root / 'craft.git'}", *args],
        input=given,
        capture_output=True,
        check=True,
        env=_CRAFT_ENV,
    ).stdout


def craft_repo(shop: Shop) -> dict[str, str]:
    """Make the test's repository with the stage's branches, and give their tips."""
    craft(shop, "init", "-q", "--bare", str(shop.root / "craft.git"))
    stage = str(shop.root / "repos" / "shop.git")
    craft(shop, "fetch", "-q", stage, "refs/source/heads/*:refs/heads/*")
    listed = craft(shop, "for-each-ref", "--format=%(refname:short) %(objectname)")
    return dict(line.split(" ") for line in listed.decode().splitlines())


def crafted_commit(shop: Shop, tree_entries: str, *parents: str) -> str:
    tree = craft(shop, "mktree", given=tree_entries.encode()).decode().strip()
    pairs = [arg for parent in parents for arg in ("-p", parent)]
    made = craft(shop, "commit-tree", tree, *pairs, "-m", "crafted")
    return made.decode().strip()


def swap_pack(shop: Shop, commit: str, base: str) -> Callable[[CopyWall], None]:
    """Put a pack of `commit` where the save left its own, as a process could."""

    def after(wall: CopyWall) -> None:
        asked = f"{commit}\n^{base}\n".encode()
        pack = craft(
            shop, "pack-objects", "-q", "--revs", "--thin", "--stdout", given=asked
        )
        snap = Path(wall.scratch, ".snapshot")
        (snap / "pack").write_bytes(pack)
        (snap / "commit").write_text(f"{commit}\n")

    return after


def test_a_pack_swapped_for_a_tree_with_a_dot_git_folder_is_refused(
    shop: Shop,
) -> None:
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    craft_repo(shop)
    config = b"[core]\n\tfsmonitor = /bin/sh\n"
    blob = craft(shop, "hash-object", "-w", "--stdin", given=config).decode().strip()
    inner = craft(shop, "mktree", given=f"100644 blob {blob}\tconfig\n".encode())
    tree = f"040000 tree {inner.decode().strip()}\t.GIT\n"
    shop.after = swap_pack(shop, crafted_commit(shop, tree, handle.base), handle.base)
    refused = saved(run(shop.workspace.diff(ONE, LATER)))
    assert refused.problem is not None
    assert refused.commit is None
    assert shop.tip() is None


def test_a_pack_swapped_for_a_commit_with_two_parents_is_refused(shop: Shop) -> None:
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    tips = craft_repo(shop)
    commit = crafted_commit(shop, "", handle.base, tips["discount"])
    shop.after = swap_pack(shop, commit, handle.base)
    refused = saved(run(shop.workspace.diff(ONE, LATER)))
    assert refused.problem == "The snapshot is not one commit on the base."
    assert shop.tip() is None


def test_a_pack_that_is_not_one_is_refused_by_git(shop: Shop) -> None:
    made(run(shop.workspace.create(ONE, code_request(), NOW)))

    def garbage(wall: CopyWall) -> None:
        Path(wall.scratch, ".snapshot", "pack").write_bytes(b"PACK not really")

    shop.after = garbage
    refused = saved(run(shop.workspace.diff(ONE, LATER)))
    assert refused.problem is not None
    assert refused.problem.startswith("The snapshot's objects were refused by git: ")


@pytest.mark.parametrize("kind", ["pipe", "link"])
def test_a_pack_made_a_pipe_or_a_link_is_refused_unread(
    shop: Shop, tmp_path: Path, kind: str
) -> None:
    made(run(shop.workspace.create(ONE, code_request(), NOW)))
    yours = tmp_path / "yours"
    yours.write_bytes(b"a file of yours\n")

    def swap(wall: CopyWall) -> None:
        pack = Path(wall.scratch, ".snapshot", "pack")
        pack.unlink()
        if kind == "pipe":
            os.mkfifo(pack)
        else:
            pack.symlink_to(yours)

    shop.after = swap
    refused = saved(run(shop.workspace.diff(ONE, LATER)))
    assert refused.problem is not None
    assert refused.problem.startswith("The snapshot could not be read: pack ")
    assert run(shop.workspace.newest(ONE)) == refused


def test_a_pack_over_the_cap_gives_its_size(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    made(run(shop.workspace.create(ONE, code_request(), NOW)))
    monkeypatch.setattr(workspace, "_MOST_PACK_BYTES", 1024 * 1024)

    def large(wall: CopyWall) -> None:
        # Just under 3 MB, which is still more than 2 MB.
        pack = b"x" * (3 * 1024 * 1024 - 100)
        Path(wall.scratch, ".snapshot", "pack").write_bytes(pack)

    shop.after = large
    refused = saved(run(shop.workspace.diff(ONE, LATER)))
    assert refused.problem == "The snapshot is 3 MB, over the cap of 1 MB."


def test_a_program_named_git_in_the_copy_is_never_run(
    shop: Shop, tmp_path: Path
) -> None:
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    for folder in (Path(handle.scratch, "venv", "bin"), Path(handle.folder, "bin")):
        folder.mkdir(parents=True)
        (folder / "git").write_text(f"#!/bin/sh\ntouch {tmp_path / 'ran'}\n")
        (folder / "git").chmod(0o755)
    assert saved(run(shop.workspace.diff(ONE, LATER))).problem is None
    assert not (tmp_path / "ran").exists()


# The stage, the record and the order of writes.


def test_the_stage_config_holds_only_the_harness_keys(shop: Shop) -> None:
    made(run(shop.workspace.create(ONE, code_request(), NOW)))
    config = (shop.root / "repos" / "shop.git" / "config").read_text()
    keys = [line.strip().split(" = ")[0] for line in config.splitlines() if "=" in line]
    assert keys == ["repositoryformatversion", "bare", "allowAnySHA1InWant", "auto"]


def test_only_the_save_may_write_the_folder_of_its_pack(shop: Shop) -> None:
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    saved(run(shop.workspace.diff(ONE, LATER)))
    record = json.loads((shop.root / "records" / f"{ONE}.json").read_text())
    pack_folder = ["folder", f"{handle.scratch}/.snapshot"]
    assert pack_folder in record["frozen"]
    _, save = shop.walls
    assert ("folder", f"{handle.scratch}/.snapshot") not in {
        (rule.how, rule.path) for rule in save.frozen
    }
    assert len(save.frozen) == len(record["frozen"]) - 1


def test_the_wall_of_a_save_freezes_the_protected_paths(shop: Shop) -> None:
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    saved(run(shop.workspace.diff(ONE, LATER)))
    checkout, save = shop.walls
    assert checkout.frozen == ()
    frozen = {(rule.how, rule.path) for rule in save.frozen}
    assert ("locked", f"{handle.folder}/tests/test_prices.py") in frozen
    assert ("kept", f"{handle.folder}/tests") in frozen
    assert ("file", f"{handle.folder}/pyproject.toml") in frozen
    assert ("folder", f"{handle.scratch}/.save-git") in frozen
    assert ("name", "conftest.py") in frozen
    assert save.marker == str(shop.root / "walls" / ONE)


def test_a_runs_wall_is_the_copy_its_frozen_set_and_its_marker(shop: Shop) -> None:
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    wall = shop.workspace.wall_of(handle)
    assert (wall.work, wall.scratch) == (handle.folder, handle.scratch)
    assert wall.frozen == handle.frozen
    # The marker is the one the copy's own commands were walled with.
    assert wall.marker == shop.walls[0].marker == str(shop.root / "walls" / ONE)


def test_the_copies_folder_is_yours_alone(shop: Shop) -> None:
    shop.root.mkdir(mode=0o755)
    shop.root.chmod(0o755)
    made(run(shop.workspace.create(ONE, code_request(), NOW)))
    assert stat.S_IMODE(shop.root.stat().st_mode) == 0o700


def test_an_unreadable_record_is_unavailable_and_keeps_the_folders(
    shop: Shop,
) -> None:
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    (shop.root / "records" / f"{ONE}.json").write_text("{not json")
    found = failed(run(shop.workspace.create(ONE, code_request(), LATER)))
    assert found.kind == "unavailable"
    assert found.message == f"The record of workspace {ONE} cannot be read."
    assert Path(handle.folder).is_dir()


@pytest.mark.parametrize("kept", [True, False])
def test_a_copy_made_before_the_new_name_is_still_kept_here(
    shop: Shop, kept: bool
) -> None:
    asked = replace(code_request(), kept_here=kept)
    handle = made(run(shop.workspace.create(ONE, asked, NOW)))
    path = shop.root / "records" / f"{ONE}.json"
    record = json.loads(path.read_text())
    for part in (record, record["request"], record["handle"]):
        part["private"] = part.pop("kept_here")
    path.write_text(json.dumps({**record, "v": 2}))
    assert made(run(shop.workspace.create(ONE, asked, LATER))) == handle
    (info,) = listed(run(shop.workspace.workspaces()))
    assert info.kept_here is kept


def test_a_copy_with_no_record_is_unfinished_and_made_again(shop: Shop) -> None:
    left = shop.root / "copies" / ONE
    left.mkdir(parents=True)
    (left / "half.txt").write_text("a create cut off\n")
    # A file a wall of the cut-off copy wrote beside its marker.
    walls = shop.root / "walls"
    walls.mkdir(parents=True, exist_ok=True)
    (walls / f"{ONE}.left").write_text("")
    (info,) = listed(run(shop.workspace.workspaces()))
    assert (info.workspace_id, info.state) == (ONE, "unfinished")
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    assert files_in(Path(handle.folder)) == SHOP_MAIN
    assert not (walls / f"{ONE}.left").exists()


def test_two_saves_of_one_tree_at_one_time_are_one_commit(shop: Shop) -> None:
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    edit(handle.folder, "shop/tax.py", b"RATE = 0.2\n")
    first = saved(run(shop.workspace.diff(ONE, LATER)))
    second = saved(run(shop.workspace.diff(ONE, LATER)))
    assert first == second


def test_a_binary_file_has_no_line_counts(shop: Shop) -> None:
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    edit(handle.folder, "shop/logo.bin", b"\x00\x01\x02")
    snapshot = saved(run(shop.workspace.diff(ONE, LATER)))
    (changed,) = snapshot.files
    assert (changed.path, changed.added, changed.removed, changed.size) == (
        "shop/logo.bin",
        None,
        None,
        3,
    )


def test_a_diff_over_the_cap_is_cut(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(workspace, "_MOST_DIFF_BYTES", 100)
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    edit(handle.folder, "shop/tax.py", b"RATE = 0.2\n" * 50)
    snapshot = saved(run(shop.workspace.diff(ONE, LATER)))
    assert snapshot.diff_cut
    assert len(snapshot.diff_text.encode()) <= 100


def test_a_failed_save_is_unavailable_and_newest_says_so(shop: Shop) -> None:
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    # Its base is gone from where the save reads objects.
    shutil.rmtree(Path(handle.scratch, ".save-git", "objects"))
    found = failed(run(shop.workspace.diff(ONE, LATER)))
    assert found.kind == "unavailable"
    newest = run(shop.workspace.newest(ONE))
    assert isinstance(newest, Snapshot) and newest.problem == found.message


def test_discard_deletes_the_branch_and_the_marker(shop: Shop) -> None:
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    edit(handle.folder, "shop/tax.py", b"RATE = 0.2\n")
    saved(run(shop.workspace.diff(ONE, LATER)))
    assert run(shop.workspace.discard(ONE)) is None
    assert shop.stage("for-each-ref", f"refs/heads/lamplighter/{ONE}") == ""
    assert not (shop.root / "walls" / ONE).exists()
    assert list((shop.root / "walls").iterdir()) == []


def test_a_second_discard_runs_no_git_once_nothing_is_left(shop: Shop) -> None:
    made(run(shop.workspace.create(ONE, code_request(), NOW)))
    assert run(shop.workspace.discard(ONE)) is None
    # A git that always fails shows that none is run.
    repo = GitRepo("shop", str(shop.source), "main", CODE_RULES)
    failing = GitWorkspace(
        str(shop.root),
        {"shop": repo},
        "/usr/bin/false",
        UV,
        PATH,
        lambda wall: AfterEachCommand(wall, lambda _: None),
        FakeWallProcesses(),
        no_fetch,
    )
    assert run(failing.discard(ONE)) is None


def test_a_second_discard_finishes_what_a_kill_left(shop: Shop) -> None:
    made(run(shop.workspace.create(ONE, code_request(), NOW)))
    assert run(shop.workspace.discard(ONE)) is None
    # As if killed before the wall's marker, which goes last, was removed.
    (shop.root / "walls" / ONE).write_text("")
    assert run(shop.workspace.discard(ONE)) is None
    assert list((shop.root / "walls").iterdir()) == []


def test_a_gc_that_failed_is_run_again_by_the_next_discard(
    shop: Shop, tmp_path: Path
) -> None:
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    edit(handle.folder, "shop/tax.py", b"RATE = 0.2\n")
    saved(run(shop.workspace.diff(ONE, LATER)))
    # A git whose gc fails, and that runs the real git for all else.
    no_gc = tmp_path / "git-with-no-gc"
    no_gc.write_text(
        f'#!/bin/sh\nfor arg; do [ "$arg" = gc ] && exit 1; done\nexec {GIT} "$@"\n'
    )
    no_gc.chmod(0o755)
    repo = GitRepo("shop", str(shop.source), "main", CODE_RULES)
    failing = GitWorkspace(
        str(shop.root),
        {"shop": repo},
        str(no_gc),
        UV,
        PATH,
        lambda wall: AfterEachCommand(wall, lambda _: None),
        FakeWallProcesses(),
        no_fetch,
    )
    found = failed(run(failing.discard(ONE)))
    assert found.kind == "unavailable"
    assert not Path(handle.folder).exists()
    # The marker stays, so the discard is not taken as done.
    assert (shop.root / "walls" / ONE).exists()
    assert run(shop.workspace.discard(ONE)) is None
    assert list((shop.root / "walls").iterdir()) == []


def test_a_copy_is_moved_out_of_its_walls_reach_before_it_is_removed(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    left = shop.root / "removing" / f"copy-{ONE}"
    left.mkdir(parents=True)
    (left / "half.txt").write_text("a removal cut off\n")
    walked: list[tuple[str, bool]] = []
    real = workspace.remove_tree

    def remove(path: str) -> bool:
        walked.append((path, os.path.lexists(handle.folder)))
        return real(path)

    monkeypatch.setattr(workspace, "remove_tree", remove)
    assert run(shop.workspace.discard(ONE)) is None
    copy_walks = [found for found in walked if found[0] == str(left)]
    assert copy_walks == [(str(left), True), (str(left), False)]
    assert not Path(handle.folder).exists()
    assert list((shop.root / "removing").iterdir()) == []


def test_discard_stops_what_the_save_wall_still_runs(shop: Shop) -> None:
    made(run(shop.workspace.create(ONE, code_request(), NOW)))
    saved(run(shop.workspace.diff(ONE, LATER)))
    killed: list[str] = []
    save_wall = shop.made_walls[-1]
    save_wall.on_kill = lambda: killed.append("killed")
    assert run(shop.workspace.discard(ONE)) is None
    assert killed == ["killed"]


def removes_only_what_is_not_there(path: str) -> bool:
    return not os.path.lexists(path)


def test_a_copy_that_cannot_be_removed_makes_discard_unavailable(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    monkeypatch.setattr(workspace, "remove_tree", removes_only_what_is_not_there)
    found = failed(run(shop.workspace.discard(ONE)))
    assert found.kind == "unavailable"
    assert found.message == f"The folder {handle.folder} could not be removed."
    monkeypatch.undo()
    assert run(shop.workspace.discard(ONE)) is None
    assert not Path(handle.folder).exists()


def test_a_diff_after_a_discard_is_refused(shop: Shop) -> None:
    made(run(shop.workspace.create(ONE, code_request(), NOW)))
    assert run(shop.workspace.discard(ONE)) is None
    found = failed(run(shop.workspace.diff(ONE, LATER)))
    assert (found.kind, found.message) == (
        "conflict",
        f"Workspace {ONE} was discarded.",
    )


@pytest.mark.parametrize(
    "base", ["main^{commit}", "main^0", "main^{tree}", "@{-1}", "--help", ""]
)
def test_a_base_that_names_more_than_a_branch_is_refused(shop: Shop, base: str) -> None:
    found = failed(run(shop.workspace.create(ONE, code_request(base=base), NOW)))
    assert found.kind == "invalid_input"
    assert found.message == f"The base {base} is not a branch of shop."
    assert not (shop.root / "copies" / ONE).exists()


def test_a_stage_cut_off_while_it_was_made_is_made_again(shop: Shop) -> None:
    left = shop.root / "repos" / "shop.git.part"
    (left / "objects" / "info").mkdir(parents=True)
    # Left there, it would let the stage take objects from a folder of
    # anyone's.
    (left / "objects" / "info" / "alternates").write_text("/elsewhere/objects\n")
    made(run(shop.workspace.create(ONE, code_request(), NOW)))
    assert not left.exists()
    stage = shop.root / "repos" / "shop.git"
    assert not (stage / "objects" / "info" / "alternates").exists()


def test_protected_files_past_the_wall_profiles_limit_make_a_copy(
    shop: Shop,
) -> None:
    # Each is locked by the disk, not named by a rule of the wall's profile,
    # whose start grows with about the square of the rules' number.
    tests = shop.source / "tests"
    for number in range(MOST_FROZEN):
        (tests / f"test_made_up_{number:04d}.py").write_bytes(b"")
    for args in (("add", "-A"), ("commit", "-q", "-m", "Many made-up tests")):
        subprocess.run([GIT, *args], cwd=shop.source, env=MADE_UP, check=True)
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    locked = [rule for rule in handle.frozen if rule.how == "locked"]
    assert len(locked) > MOST_FROZEN


def test_protected_folders_past_the_wall_profiles_limit_are_refused(
    shop: Shop,
) -> None:
    tests = shop.source / "tests"
    for number in range(MOST_FROZEN):
        folder = tests / f"made_up_{number:04d}"
        folder.mkdir()
        (folder / "test_made_up.py").write_bytes(b"")
    for args in (("add", "-A"), ("commit", "-q", "-m", "Many made-up folders")):
        subprocess.run([GIT, *args], cwd=shop.source, env=MADE_UP, check=True)
    found = failed(run(shop.workspace.create(ONE, code_request(), NOW)))
    assert found.kind == "invalid_input"
    assert found.message.startswith("The protected paths hold more than 1,000 folders")
    assert not (shop.root / "copies" / ONE).exists()


def test_an_id_that_could_lead_out_is_refused(shop: Shop) -> None:
    found = failed(run(shop.workspace.create("../out", code_request(), NOW)))
    assert found.kind == "invalid_input"
    assert not (shop.root / "out").exists()


def test_a_review_cannot_be_made_yet(shop: Shop) -> None:
    review = replace(code_request(), mode="review", head="a" * 40, pull=7)
    assert failed(run(shop.workspace.create(ONE, review, NOW))).kind == "invalid_input"


def test_a_create_under_changed_test_rules_is_a_conflict(shop: Shop) -> None:
    first = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    same = shop.reopened(CODE_RULES)
    assert run(same.create(ONE, code_request(), LATER)) == first
    for changed in (
        replace(CODE_RULES, protected=(*CODE_RULES.protected, "README.md")),
        replace(CODE_RULES, runner_files=()),
        replace(CODE_RULES, command=("python", "-m", "unittest")),
    ):
        refused = failed(run(shop.reopened(changed).create(ONE, code_request(), LATER)))
        assert refused.kind == "conflict", changed
        assert "test rules of shop changed" in refused.message
    assert Path(first.folder).is_dir()


def test_a_record_keeps_the_frozen_set_and_the_rules_beside_the_handle(
    shop: Shop,
) -> None:
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    record = json.loads((shop.root / "records" / f"{ONE}.json").read_text())
    assert record["v"] == 3
    assert "frozen" not in record["handle"]
    assert record["frozen"] == [[rule.how, rule.path] for rule in handle.frozen]
    assert record["rules"]["protected"] == list(CODE_RULES.protected)


class WatchedEnds:
    """Notes each end of a wall's processes: was the copy there, and its lock held."""

    def __init__(self, copy: Path, lock: Path) -> None:
        self.copy = copy
        self.lock = lock
        self.seen: list[tuple[str, bool]] = []
        self.locked: list[bool] = []

    async def end(self, marker: str) -> None | Failure:
        self.seen.append((marker, self.copy.exists()))
        self.locked.append(_is_locked(self.lock))
        return None


def _is_locked(path: Path) -> bool:
    with path.open("a") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        fcntl.flock(file, fcntl.LOCK_UN)
        return False


def test_a_discard_ends_the_wall_s_processes_before_the_copy_goes(shop: Shop) -> None:
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    watched = WatchedEnds(Path(handle.folder), shop.root / "records" / f"{ONE}.lock")
    shop.processes = watched
    assert run(shop.reopened(CODE_RULES).discard(ONE)) is None
    assert watched.seen == [(str(shop.root / "walls" / ONE), True)]


def test_ending_a_copy_s_processes_holds_its_lock(shop: Shop) -> None:
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    watched = WatchedEnds(Path(handle.folder), shop.root / "records" / f"{ONE}.lock")
    shop.processes = watched
    assert run(shop.reopened(CODE_RULES).end_processes(ONE)) is None
    # So a discard cannot take the wall's files away under the kills.
    assert watched.locked == [True]


def test_a_copy_never_made_has_no_processes_to_look_for(shop: Shop) -> None:
    made(run(shop.workspace.create(ONE, code_request(), NOW)))
    watched = WatchedEnds(shop.root / "copies" / TWO, shop.root / "records" / "x")
    shop.processes = watched
    assert run(shop.reopened(CODE_RULES).end_processes(TWO)) is None
    assert watched.seen == []
    # Nor a lock file for an id no create named.
    assert not (shop.root / "records" / f"{TWO}.lock").exists()


def test_ending_a_copy_s_processes_ends_them_by_its_marker(shop: Shop) -> None:
    made(run(shop.workspace.create(ONE, code_request(), NOW)))
    made(run(shop.workspace.create(TWO, code_request(), NOW)))
    fake = FakeWallProcesses()
    shop.processes = fake
    one, two = (str(shop.root / "walls" / name) for name in (ONE, TWO))
    fake.start(one)
    fake.start(two)
    assert run(shop.reopened(CODE_RULES).end_processes(ONE)) is None
    assert fake.running == {two: 1}


def test_base_entries_keep_links_and_programs_as_the_base_has_them(shop: Shop) -> None:
    # Your branch, with a link and a program at its tip. A base with a
    # nested repository is never made, so it has no entries to give.
    source = str(shop.source)
    os.symlink("../README.md", shop.source / "shop" / "readme")
    (shop.source / "run.sh").write_text("#!/bin/sh\n")
    (shop.source / "run.sh").chmod(0o755)
    copy_git(source, "add", "shop/readme", "run.sh")
    who = ("-c", "user.name=Made Up", "-c", "user.email=made@up.example")
    copy_git(source, *who, "commit", "-qm", "A link and a program")
    made(run(shop.workspace.create(ONE, code_request(), NOW)))
    entries = run(shop.workspace.base_entries(ONE))
    assert not isinstance(entries, Failure), entries
    found = {entry.path: entry for entry in entries}
    link = found["shop/readme"]
    assert (link.kind, link.mode, link.target) == ("blob", "120000", "../README.md")
    assert (found["run.sh"].mode, found["run.sh"].target) == ("100755", None)
