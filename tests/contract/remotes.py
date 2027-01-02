"""Each repository remote adapter the contract tests run on, over the made-up shop."""

import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

from lamplighter.adapters.git_remote import GitRemote, script_helper
from lamplighter.adapters.in_memory import InMemoryRepoRemote, MadeUpPull, MadeUpRepo
from lamplighter.ports import RepoRemote
from tests.contract.made_up_git import GIT, MADE_UP
from tests.github_sign_in import signed_in as sign_in
from tests.github_sign_in import signed_out
from tests.workspace_kit import SHOP_DISCOUNT, SHOP_FORK, SHOP_MAIN

# A pull request from a branch of the shop, and one from a fork.
OWN, FORK = 4, 7
# Made up. Over `file://` git asks for no sign-in, so it is never used.
TOKEN = "made-up-token"

# Makes a remote of the made-up shop, signed in or not.
type RemoteMaker = Callable[[bool], RepoRemote]


def _in_memory(_: Path) -> RemoteMaker:
    def make(signed_in: bool) -> RepoRemote:
        repo = MadeUpRepo(
            branches={"main": SHOP_MAIN, "discount": SHOP_DISCOUNT, "fork-7": SHOP_FORK}
        )
        pulls = {
            OWN: MadeUpPull("discount", own=True),
            FORK: MadeUpPull("fork-7", own=False),
        }
        return InMemoryRepoRemote({"shop": repo}, {"shop": pulls}, signed_in)

    return make


def _git(root: Path) -> RemoteMaker:
    remote = root / "remote.git"
    made_up_remote(root / "work", remote)

    def make(signed_in: bool) -> RepoRemote:
        return GitRemote(
            str(root / "copies"),
            {"shop": remote.as_uri()},
            GIT,
            MADE_UP["PATH"],
            script_helper(sys.executable),
            sign_in(TOKEN) if signed_in else signed_out,
        )

    return make


def made_up_remote(work: Path, remote: Path) -> None:
    """Make a bare repository at `remote` with the shop's history and pulls.

    `discount` and the fork's change each come after main's one commit,
    as a branch made from main would, and main's commit has a tag. The
    fork's head is only under `refs/pull/`, as GitHub keeps it.
    """
    work.mkdir(parents=True)
    _run(work, "init", "-q", "-b", "main")
    # Another message than the made-up source's main, so the remote's
    # main is another commit with the same files, as a clone that has
    # moved on would have.
    _commit(work, SHOP_MAIN, "The remote's main branch")
    # A fetch from a URL follows annotated tags unless told not to.
    _run(work, "tag", "-a", "-m", "The first release", "v1")
    for branch, files in (("discount", SHOP_DISCOUNT), ("fork-7", SHOP_FORK)):
        _run(work, "switch", "-q", "-c", branch, "main")
        _commit(work, files, f"The {branch} branch")
    # The one checked out here is the remote's default branch.
    _run(work, "switch", "-q", "main")
    _run(work, "clone", "-q", "--bare", str(work), str(remote))
    _run(remote, "update-ref", f"refs/pull/{OWN}/head", "refs/heads/discount")
    _run(remote, "update-ref", f"refs/pull/{FORK}/head", "refs/heads/fork-7")
    _run(remote, "update-ref", "-d", "refs/heads/fork-7")


def remote_with_a_pull(
    tmp_path: Path, main: Mapping[str, bytes], head: Mapping[str, bytes]
) -> Path:
    """Make a bare remote whose pull request 4 is `head`, a branch from `main`.

    Every file is committed, even one a `.gitignore` names, as `git add
    -f` would.
    """
    work, origin = tmp_path / "remote-work", tmp_path / "remote.git"
    work.mkdir()
    _run(work, "init", "-q", "-b", "main")
    _commit(work, main, "The main branch")
    _run(work, "switch", "-q", "-c", "pull")
    _commit(work, head, "The pull branch")
    _run(work, "clone", "-q", "--bare", str(work), str(origin))
    _run(origin, "update-ref", "refs/pull/4/head", "refs/heads/pull")
    return origin


def _commit(work: Path, files: Mapping[str, bytes], message: str) -> None:
    _run(work, "rm", "-q", "-r", "--ignore-unmatch", ".")
    for path, data in files.items():
        (work / path).parent.mkdir(parents=True, exist_ok=True)
        (work / path).write_bytes(data)
    _run(work, "add", "-f", "-A")
    _run(work, "commit", "-q", "-m", message)


def _run(folder: Path, *args: str) -> None:
    subprocess.run([GIT, *args], cwd=folder, env=MADE_UP, check=True)


KINDS: dict[str, Callable[[Path], RemoteMaker]] = {
    "in_memory": _in_memory,
    "git": _git,
}
