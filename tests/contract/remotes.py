"""Each repository remote adapter the contract tests run on, over the made-up shop."""

import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

from lamplighter.adapters import FakeSecrets
from lamplighter.adapters.git_remote import GitRemote
from lamplighter.adapters.in_memory import InMemoryRepoRemote, MadeUpPull, MadeUpRepo
from lamplighter.ports import RepoRemote
from tests.contract.workspaces import GIT, MADE_UP
from tests.workspace_kit import SHOP_DISCOUNT, SHOP_MAIN

# A fork's change, which only a pull request brings.
SHOP_FORK = {**SHOP_MAIN, "shop/tax.py": b"RATE = 0.2\n"}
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
        secrets = FakeSecrets({"github_git": TOKEN} if signed_in else {})
        return GitRemote(
            str(root / "copies"),
            {"shop": remote.as_uri()},
            GIT,
            MADE_UP["PATH"],
            sys.executable,
            secrets,
            lambda _: None,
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
    _commit(work, SHOP_MAIN, "The main branch")
    # A fetch from a URL follows annotated tags unless told not to.
    _run(work, "tag", "-a", "-m", "The first release", "v1")
    for branch, files in (("discount", SHOP_DISCOUNT), ("fork-7", SHOP_FORK)):
        _run(work, "switch", "-q", "-c", branch, "main")
        _commit(work, files, f"The {branch} branch")
    _run(work, "clone", "-q", "--bare", str(work), str(remote))
    _run(remote, "update-ref", f"refs/pull/{OWN}/head", "refs/heads/discount")
    _run(remote, "update-ref", f"refs/pull/{FORK}/head", "refs/heads/fork-7")
    _run(remote, "update-ref", "-d", "refs/heads/fork-7")


def _commit(work: Path, files: Mapping[str, bytes], message: str) -> None:
    _run(work, "rm", "-q", "-r", "--ignore-unmatch", ".")
    for path, data in files.items():
        (work / path).parent.mkdir(parents=True, exist_ok=True)
        (work / path).write_bytes(data)
    _run(work, "add", "-A")
    _run(work, "commit", "-q", "-m", message)


def _run(folder: Path, *args: str) -> None:
    subprocess.run([GIT, *args], cwd=folder, env=MADE_UP, check=True)


KINDS: dict[str, Callable[[Path], RemoteMaker]] = {
    "in_memory": _in_memory,
    "git": _git,
}
