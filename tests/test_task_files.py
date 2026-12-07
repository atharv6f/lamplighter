"""The task files are what git lists, read as they are, with links never followed."""

import os
from pathlib import Path

from lamplighter.app.git_output import git_output
from lamplighter.app.task_files import (
    GATE,
    ignored_task_files,
    task_files,
    task_files_at,
)
from lamplighter.bench import TaskFile
from lamplighter.ports import Failure
from tests.bench_kit import git


def _checkout(root: Path) -> Path:
    task = root / "bench" / "tasks" / "made-up"
    task.mkdir(parents=True)
    (task / "plain.txt").write_text("plain\n")
    (task / "run.sh").write_text("#!/bin/sh\n")
    os.chmod(task / "run.sh", 0o755)
    (task / "gone.txt").write_text("gone\n")
    (root / "bench" / "split.toml").write_text('seed = "s"\n')
    (root / "other.txt").write_text("not a task file\n")
    git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "Made up")
    return root


def _by_path(found: list[TaskFile] | Failure) -> dict[str, TaskFile]:
    assert isinstance(found, list)
    return {f.path: f for f in found}


def test_tracked_and_new_files_are_listed_with_their_bytes_and_bit(
    tmp_path: Path,
) -> None:
    root = _checkout(tmp_path)
    (root / "bench" / "tasks" / "made-up" / "new.txt").write_text("new\n")
    found = _by_path(task_files(root, GATE))
    assert sorted(found) == [
        "bench/split.toml",
        "bench/tasks/made-up/gone.txt",
        "bench/tasks/made-up/new.txt",
        "bench/tasks/made-up/plain.txt",
        "bench/tasks/made-up/run.sh",
    ]
    assert found["bench/tasks/made-up/plain.txt"] == TaskFile(
        "bench/tasks/made-up/plain.txt", b"plain\n", executable=False, link=False
    )
    assert found["bench/tasks/made-up/run.sh"].executable


def test_a_link_is_read_as_its_target_and_never_followed(tmp_path: Path) -> None:
    root = _checkout(tmp_path)
    os.symlink("../../../other.txt", root / "bench" / "tasks" / "made-up" / "link")
    link = _by_path(task_files(root, GATE))["bench/tasks/made-up/link"]
    assert link == TaskFile(
        "bench/tasks/made-up/link", b"../../../other.txt", executable=False, link=True
    )


def test_a_deleted_tracked_file_is_left_out(tmp_path: Path) -> None:
    root = _checkout(tmp_path)
    (root / "bench" / "tasks" / "made-up" / "gone.txt").unlink()
    assert "bench/tasks/made-up/gone.txt" not in _by_path(task_files(root, GATE))


def test_an_ignored_file_is_not_listed_and_is_named_as_ignored(tmp_path: Path) -> None:
    root = _checkout(tmp_path)
    (root / ".gitignore").write_text("*.db\n")
    (root / "bench" / "tasks" / "made-up" / "data.db").write_text("")
    assert "bench/tasks/made-up/data.db" not in _by_path(task_files(root, GATE))
    assert ignored_task_files(root, GATE) == ["bench/tasks/made-up/data.db"]


def test_a_folder_that_is_no_checkout_is_unavailable(tmp_path: Path) -> None:
    found = task_files(tmp_path, GATE)
    assert isinstance(found, Failure) and found.kind == "unavailable"


def test_a_commit_s_files_read_as_the_folder_s_did_then(tmp_path: Path) -> None:
    root = _checkout(tmp_path)
    os.symlink("../../../other.txt", root / "bench" / "tasks" / "made-up" / "link")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "Made-up link")
    then = task_files(root, GATE)
    head = git_output(root, "rev-parse", "HEAD")
    assert head is not None
    revision = head.decode().strip()
    # Neither a later commit nor an edit not committed changes what it was.
    (root / "bench" / "tasks" / "made-up" / "plain.txt").write_text("changed\n")
    git(root, "commit", "-qam", "Made-up change")
    (root / "bench" / "tasks" / "made-up" / "run.sh").unlink()
    assert _by_path(task_files_at(root, GATE, revision)) == _by_path(then)


def test_a_commit_that_is_not_there_is_unavailable(tmp_path: Path) -> None:
    root = _checkout(tmp_path)
    found = task_files_at(root, GATE, "0" * 40)
    assert isinstance(found, Failure) and found.kind == "unavailable"
