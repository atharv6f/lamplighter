"""The port that copies one of your repositories for a task, and saves what changed."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal, Protocol

from lamplighter.ports.failure import Failure
from lamplighter.ports.test_rules import TestRules
from lamplighter.ports.workspace_rules import FrozenPath, TreeEntry

type WorkspaceMode = Literal["code", "review"]
type ChangeStatus = Literal["added", "modified", "deleted", "type_changed"]
type WorkspaceState = Literal["ready", "discarded", "unfinished"]


@dataclass(frozen=True, slots=True)
class WorkspaceRequest:
    """What a row asks for: a repository, a base, and for a review the head.

    `base` is a branch of your repository, a commit of one, or None for
    its default branch; in review mode it is the merge base, a commit of
    the base branch fetched with the pull request. `head` is None in code
    mode, where the copy starts at the base. In review mode it is the
    fetched head of pull request `pull`, and `head_is_own` says a branch
    of the repository itself holds it. `kept_here` says the copy may reach
    no model off this Mac, and `job` names the job whose workspace this
    is, or is None.
    """

    repo: str
    base: str | None
    head: str | None
    mode: WorkspaceMode
    pull: int | None
    kept_here: bool
    head_is_own: bool
    job: str | None


@dataclass(frozen=True, slots=True)
class WorkspaceHandle:
    """One workspace: its id, its folders, its branch and its commits.

    `folder` is the copy and `scratch` its scratch folder, both absolute.
    `base` and `head` are commits. `tainted` and `kept_here` are the marks
    the record has now, which a later session on the copy takes on.
    `frozen` is the copy's frozen set, worked out from the head's tree when
    the copy was made: what every command in the copy, and the file tools,
    may read and not change. `accounts` is the id of the GitHub account each
    of its repositories was fetched with, by the repository's name, and the
    only one it is pushed with. It has none for a repository of your settings.
    """

    workspace_id: str
    repo: str
    folder: str
    scratch: str
    branch: str
    base: str
    head: str
    mode: WorkspaceMode
    pull: int | None
    tainted: bool
    kept_here: bool
    head_is_own: bool
    frozen: tuple[FrozenPath, ...]
    accounts: Mapping[str, str] = field(default_factory=dict[str, str])


@dataclass(frozen=True, slots=True)
class ChangedFile:
    """One path the snapshot changed against the base.

    `size` is the file's size in bytes in the snapshot, 0 when deleted.
    `added` and `removed` are lines, and None for a binary file.
    """

    path: str
    status: ChangeStatus
    added: int | None
    removed: int | None
    size: int


@dataclass(frozen=True, slots=True)
class Snapshot:
    """One save of a copy: its commit, what changed, and the diff's text.

    `problem` says why the save was refused or failed, in words, and then
    there is no commit, no tree and no change. A save with a changed file
    has some text, even when the only change is an empty file or a mode.
    `diff_cut` says the text was cut. `not_plain_python` lists the Python
    files added or changed that `is_plain_python` refuses, or that are
    links, in the order of `files`: Python reads the file a link leads to,
    whatever its name, and the diff shows only where it leads.
    """

    commit: str | None
    tree: str | None
    files: tuple[ChangedFile, ...]
    added: int
    removed: int
    diff_text: str
    diff_cut: bool
    problem: str | None
    not_plain_python: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class WorkspaceInfo:
    """One workspace as the list shows it.

    An `unfinished` one is a copy with no record, which a create cut off
    left; it has no base, tip, time or request.
    """

    workspace_id: str
    repo: str
    state: WorkspaceState
    base: str | None
    branch_tip: str | None
    created_at: str | None
    tainted: bool
    kept_here: bool
    job: str | None
    request: WorkspaceRequest | None


class Workspace(Protocol):
    """Copies of your repositories, one per task, apart from yours.

    Callers can rely on this:

    - `create` leaves the source repository as it was: its branches,
      files, index and `.git`. It never writes there.
    - `create` gives the copy's frozen set on its handle: the set of
      `frozen_set` over the head's tree and the repository's test rules,
      or in review mode `review_rules` of them, which protect nothing.
      A create of an id whose record was made under other test rules
      gives `conflict`, since its frozen set no longer fits them.
    - `create` with an id that has a `ready` record gives that record's
      handle, with `tainted` and `kept_here` as the record has them now,
      when the request is the same. It gives `conflict` when the request
      differs or the record is `discarded`. A create that was killed part
      way is begun again, once the processes left behind its wall are
      ended, as `end_processes` does; while some may still run, it gives
      `unavailable`. A create that fails ends them before it removes
      what it made, and leaves that in place while some may still run.
      Two ids give two folders and two branches.
    - A repository not in the settings, a base that is not a commit of
      your repository's branches (in review mode, of the base branch
      fetched for the workspace), a head in code mode, a head in review
      mode other than the pull request's head fetched for the workspace,
      or a base with no `uv.lock` for a copy that gets a venv, below, is
      `invalid_input`.
    - For a repository whose env is uv, `create` gives the copy a venv in
      its scratch, synced offline behind the copy's wall; in review mode
      only when `head_is_own`, so a fork's change gets none. The packages
      are fetched, with the network and outside a wall, only from an
      export of the base, and only when the base's lock, its
      `pyproject.toml` or its `.python-version` differ from the last fill.
      The sync's own files in the copy are in no snapshot. When a review's
      head is not its base, its sync builds the pull request's own project,
      which may need packages the cache lacks or not build at all: when it
      fails, the copy is made with no venv and the cache is kept, so the
      tests' own sync says they could not run.
    - `diff` saves the copy as a snapshot and gives the change from the
      base. The snapshot holds the files of the copy as they are on disk,
      though an adapter may leave out a file the head does not have that
      a `.gitignore` in the copy names; nothing in the copy's `.git` is
      read to make it, and no ignore file outside the copy. The stage's
      branch moves only to a snapshot whose tree passed the tree check. A
      refused tree gives a snapshot with `problem` set and no commit, and
      the branch stays where it was.
    - `newest` gives the outcome of the newest save and changes nothing:
      its snapshot, or one with `problem` when that save was refused or
      failed, so a caller never acts on an older tree than the last save
      saw. None when no save has run.
    - `base_entries` gives the entries of the copy's base tree, less its
      folders, and changes nothing, so a rule can tell a file you have
      from one the agent added. For a discarded copy it is `conflict`,
      since its base may be gone with its branches.
    - `export` writes the files of a snapshot into an empty folder, with
      every path the given rules protect exactly as the base has it, and
      without the files the snapshot added under a protected folder, or
      put where the folder of a protected path or of a kept file is, or
      inside a path where the base keeps a file.
      With rules that protect nothing, it writes the snapshot as it is.
      It runs nothing from the tree. An export that fails part way leaves
      part of the files in the folder, so a retry needs a new empty one.
    - `discard` removes the copy, its scratch and its branches and keeps
      a record that it was discarded. A `discard` of a discarded record
      finishes any step a kill cut off and gives None, so twice is the
      same as once. A `discard` of an id with no record is `conflict`.
      It ends the processes left behind the copy's wall first, as
      `end_processes` does. When some may still run, it removes the copy
      all the same, out of their reach, and gives `unavailable` with
      effect `done`; a later `discard` ends them again, and gives None
      once none is left.
    - `end_processes` kills every process left behind the copy's wall,
      as a command can leave one that quits its process group. It gives
      None once none is left, and for an id whose wall was never up. It
      gives `unavailable` when some may still run.
    - `mark_tainted` marks the record, and a second call does nothing. That
      mark is never taken off.
    - `mark_kept_here` marks the record as worked in by a run kept on this Mac,
      last at `at`. `send_out` takes that mark off with your yes, given at
      `said_at`, and gives the handle as it is then. A run kept here that
      worked in the copy after your yes keeps it marked.
    - Each method that writes holds the workspace's lock and, for the
      stage, the stage's lock, so two processes never write one record,
      one copy's save or one stage at once.
    - Only `create` reads the source, and nothing in this port contacts a
      remote but a fill of a uv cache, above. Every command that reads the
      copy after `create` has handed it out runs behind the copy's wall.
    - No method raises for an expected failure.
    """

    async def create(
        self, workspace_id: str, request: WorkspaceRequest, now: str
    ) -> WorkspaceHandle | Failure:
        """Make the copy, or give the one this id already names."""
        ...

    async def diff(self, workspace_id: str, now: str) -> Snapshot | Failure:
        """Save the copy as a snapshot, and give its change from the base."""
        ...

    async def newest(self, workspace_id: str) -> Snapshot | None | Failure:
        """Give the outcome of the newest save, without saving."""
        ...

    async def base_entries(self, workspace_id: str) -> tuple[TreeEntry, ...] | Failure:
        """Give the entries of the copy's base tree, less its folders."""
        ...

    async def export(
        self, workspace_id: str, commit: str, dest: str, rules: TestRules
    ) -> None | Failure:
        """Write a snapshot's files into `dest`, protected ones as the base has them."""
        ...

    async def discard(self, workspace_id: str) -> None | Failure:
        """Remove the copy, its scratch and its branches, and keep the record."""
        ...

    async def mark_tainted(self, workspace_id: str) -> None | Failure:
        """Mark the workspace as read by a run that read text from outside."""
        ...

    async def mark_kept_here(self, workspace_id: str, at: str) -> None | Failure:
        """Mark the workspace as worked in by a run kept on this Mac, last at `at`."""
        ...

    async def send_out(
        self, workspace_id: str, said_at: str
    ) -> WorkspaceHandle | Failure:
        """Take the kept mark off by your yes, unless it is newer than the yes."""
        ...

    async def workspaces(self) -> tuple[WorkspaceInfo, ...] | Failure:
        """List every workspace, and every copy no create finished."""
        ...

    async def end_processes(self, workspace_id: str) -> None | Failure:
        """Kill every process left behind the copy's wall."""
        ...
