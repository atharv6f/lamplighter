"""The stage: the bare repository of the harness's own that copies come from.

The git workspace fetches your repository into it, and the repository
remote fetches pull requests and branches into it, each under its lock.
"""

import os

from lamplighter.adapters.durable_files import sync_folder, write_durably
from lamplighter.adapters.remove_tree import remove_tree
from lamplighter.adapters.stage_git import StageGit
from lamplighter.ports import Failure

# Where `fetch_branches` keeps the remote's branches, and the commit its
# default branch is at.
REMOTE_HEADS = "refs/lamplighter/heads/"
REMOTE_DEFAULT = "refs/lamplighter/default"


def make_root(root: str) -> None:
    """Make the copies' folder `root`, yours alone, with its folder of stages."""
    # Yours alone: a copy or a stage may hold what your repositories keep
    # private.
    os.makedirs(root, mode=0o700, exist_ok=True)
    os.chmod(root, 0o700)
    os.makedirs(os.path.join(root, "repos"), exist_ok=True)


def folder_name(repo: str) -> str:
    """Give the name of a folder of `repo`'s: one part, whatever its name is.

    A name on GitHub, `owner/name`, has a slash. No name in the settings and
    none on GitHub has an `@`, so two repositories never share a folder.
    """
    return repo.replace("/", "@")


def stage_path(root: str, repo: str) -> str:
    """Give the stage of `repo` under the copies' folder `root`."""
    return os.path.join(root, "repos", f"{folder_name(repo)}.git")


def stage_lock(root: str, repo: str) -> str:
    """Give the lock file every writer of `repo`'s stage holds."""
    return os.path.join(root, "repos", f"{folder_name(repo)}.lock")


async def make_stage(git: StageGit, stage: str) -> Failure | None:
    """Make the stage beside its place and move it in, so a kill leaves none."""
    part = f"{stage}.part"
    if not remove_tree(part):
        return _unavailable(git, f"The folder {part} could not be removed.")
    started = await git.run(part, ["init", "-q", "--bare", part])
    if isinstance(started, Failure):
        return started
    if started.code != 0:
        return _unavailable(git, f"git init failed: {started.error_line()}")
    # Only these keys, so nothing git or you add by default is in it.
    write_durably(
        os.path.join(part, "config"),
        b"[core]\n\trepositoryformatversion = 0\n\tbare = true\n"
        b"[uploadpack]\n\tallowAnySHA1InWant = true\n"
        b"[gc]\n\tauto = 0\n",
    )
    os.rename(part, stage)
    sync_folder(os.path.dirname(stage))
    return None


def _unavailable(git: StageGit, message: str) -> Failure:
    return Failure(
        kind="unavailable", effect="none", message=message, source=git.source
    )
