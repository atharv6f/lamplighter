"""The git workspace under kills: a kill at any line of its own code loses nothing.

Each seed makes a workspace, edits its copy at random, saves, marks and
exports it, and discards it. Each of those calls is killed once at a
random line of the adapter's code, and then made again by a new process,
as the service does after a restart. After every call the source must
hash the same, a mark once given must still be on, each export must be
the newest saved tree with the base's protected files, and a discarded
id can be neither made nor saved again and has no copy, scratch or
branch left.

A kill is an exception no code catches, raised at a line, as `kill_kit`
does for the chat. Once it is raised the process counts as dead, whatever
the adapter's `finally` blocks then do, and each process after it is a
new `GitWorkspace` with new memory on the same folders. A dead process's
files are closed, so the files a killed call left open are closed too,
and the locks they held let go.

The process runner, `own_process.py`, is left out, so no kill lands
while git or uv runs. Those start in a session of their own, so a real
kill of the harness leaves them to finish beside the next process. Git
guards each of its own writes with a lock file of its own, so the worst
that meeting gives is a call that fails and is made again; and the uv
cache's stamp is written only once uv has ended with 0, which
`test_uv_env.py` shows.
"""

import asyncio
import dataclasses
import gc
import os
import random
import stat
import subprocess
import sys
from collections import Counter
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from pathlib import Path
from types import FrameType
from typing import Any

import pytest

from lamplighter.adapters import FakeWallProcesses, SystemClock, git_workspace
from lamplighter.adapters.git_workspace import GitRepo, GitWorkspace
from lamplighter.adapters.in_memory import MadeUpRepo
from lamplighter.ports import CopyWall, Executor, Failure, Snapshot, TestRules
from tests.contract.workspaces import GIT, made_up_source, tree_hash
from tests.direct_executor import DirectExecutor
from tests.github_sign_in import no_fetch
from tests.workspace_kit import (
    CODE_RULES,
    NOW,
    SHOP_MAIN,
    code_request,
    files_in,
    listed,
)

ONE = "w" + "1" * 16
SEEDS = 50
PATH = os.environ.get("PATH", "/usr/bin:/bin")
# The files of the adapter a kill may land in: all of its own code but the
# process runner.
_ADAPTER = Path(git_workspace.__file__).parent
_KILLABLE = {
    str(path) for path in _ADAPTER.glob("*.py") if path.name != "own_process.py"
}
# The folder the rules protect that the edits change.
# No edit makes a runner file or `pyproject.toml`, so `tests/` is the only
# protected path a snapshot can change.
_PROTECTED = "tests/"
_CALLS = ("create", "save", "mark_tainted", "mark_kept_here", "export", "discard")
# Half the seeds give the copy a uv environment, from a project with no
# packages and a stand-in for uv.
_UV_MAIN = {
    **SHOP_MAIN,
    "pyproject.toml": b'[project]\nname = "shop"\nversion = "0.1.0"\n',
    "uv.lock": b"version = 1\n# made up\n",
}
_UV_RULES = dataclasses.replace(CODE_RULES, env="uv")
# The stand-in's fill leaves a package in the cache, and its offline sync
# fails on a cache that lacks it, as uv's does.
_STAND_IN = """#!{python}
import os, sys
package = os.path.join(os.environ["UV_CACHE_DIR"], "made-up-package")
if "--offline" not in sys.argv:
    open(package, "w").close()
elif not os.path.exists(package):
    print("a made-up miss: the cache lacks a package")
    sys.exit(2)
os.makedirs(os.path.join(os.environ["UV_PROJECT_ENVIRONMENT"], "bin"), exist_ok=True)
"""

type Call = Callable[[GitWorkspace], Coroutine[Any, Any, object]]


class Killed(BaseException):
    """The kill: like SIGKILL, nothing in the adapter can catch it."""


class LineKill:
    """Counts the lines the adapter runs, and raises `Killed` at line `at`."""

    def __init__(self, at: int | None) -> None:
        self.at = at
        self.lines = 0
        self.fired = False

    def call(self, frame: FrameType, event: str, arg: object) -> Any:
        # A frame of other code is not traced, so its lines are not counted.
        return self.line if frame.f_code.co_filename in _KILLABLE else None

    def line(self, frame: FrameType, event: str, arg: object) -> Any:
        if event == "line":
            self.lines += 1
            if self.lines == self.at:
                self.fired = True
                raise Killed
        return self.line


@dataclass
class Shop:
    """The made-up shop, the workspace's folders, and what the seed has seen."""

    root: Path
    source: Path
    source_hash: str
    rng: random.Random
    base: dict[str, bytes]
    rules: TestRules
    uv: str
    # The most lines each call has run with no kill, shared by every seed.
    lines: dict[str, int]
    exports: int = 0
    # The copy's files at the newest save that ended, and its commit.
    saved: dict[str, bytes] = field(default_factory=dict[str, bytes])
    commit: str | None = None
    tainted: bool = False
    kept_here: bool = False
    # How many calls of each name a kill cut off, and how many it missed.
    killed: dict[str, int] = field(default_factory=dict[str, int])
    missed: dict[str, int] = field(default_factory=dict[str, int])
    # Each promise found broken in the moment between a kill and the redo.
    wrong: list[str] = field(default_factory=list[str])

    def process(self) -> GitWorkspace:
        """Give a new process's workspace on the same folders."""
        repo = GitRepo("shop", str(self.source), "main", self.rules)
        return GitWorkspace(
            str(self.root),
            {"shop": repo},
            GIT,
            self.uv,
            PATH,
            _walls,
            FakeWallProcesses(),
            no_fetch,
        )

    @property
    def copy(self) -> Path:
        return self.root / "copies" / ONE

    @property
    def scratch(self) -> Path:
        return self.root / "scratch" / ONE


def _walls(wall: CopyWall) -> Executor:
    return DirectExecutor(Path(wall.work), SystemClock())


def new_shop(folder: Path, seed: int, uv: bool, lines: dict[str, int]) -> Shop:
    """Make the source and a stand-in uv; `uv` says if the copy gets a venv."""
    base = _UV_MAIN if uv else SHOP_MAIN
    source = folder / "sources" / "shop"
    made_up_source(source, MadeUpRepo(branches={"main": base}))
    program = folder / "uv"
    program.write_text(_STAND_IN.format(python=sys.executable))
    program.chmod(stat.S_IRWXU)
    return Shop(
        root=folder / "workspaces",
        source=source,
        source_hash=tree_hash(source),
        rng=random.Random(seed),
        base=base,
        rules=_UV_RULES if uv else CODE_RULES,
        uv=str(program),
        lines=lines,
    )


def run_in_process(shop: Shop, call: Call, at: int | None) -> tuple[object, int]:
    """Run one call in a new process, killed at line `at` of the adapter.

    Gives what the call returned, or `Killed`, and how many lines it ran.
    """
    kill = LineKill(at)
    tracing, files = sys.gettrace(), open_files()
    sys.settrace(kill.call)
    try:
        ended: object = asyncio.run(call(shop.process()))
    except Killed:
        ended = Killed
    finally:
        sys.settrace(tracing)
    if not kill.fired:
        # A process lives on after a call, so a call must close its files.
        left = open_files() - files
        assert left == set(), f"a call left files open: {left}"
        return ended, kill.lines
    # A `finally` may turn the kill into a failure value, but a dead
    # process returns nothing. Its files are closed, which an unwind by
    # `Killed` does not do for a descriptor opened before its `try`. The
    # killed call's file objects are collected first: one left for later
    # would close its number again once a later call had reused it.
    gc.collect()
    for descriptor in open_files() - files:
        os.close(descriptor)
    return Killed, kill.lines


def open_files() -> set[int]:
    """Give each file descriptor this process has open."""
    return {int(name) for name in os.listdir("/dev/fd") if is_open(int(name))}


def is_open(descriptor: int) -> bool:
    # The listing's own descriptor is listed, and closed once it ends.
    try:
        os.fstat(descriptor)
    except OSError:
        return False
    return True


def run_killed(shop: Shop, name: str, call: Call) -> object:
    """Kill the call at a random line of all it may run, then make it again.

    Gives what the call returned in the process after the kill. A call
    that ran more lines than the count raises the count, so later kills
    reach its end too.
    """
    at = shop.rng.randint(1, shop.lines[name])
    first, ran = run_in_process(shop, call, at)
    tally = shop.killed if first is Killed else shop.missed
    tally[name] = tally.get(name, 0) + 1
    if first is Killed:
        shop.wrong += [f"after a kill in {name}, {w}" for w in handed_out_wrong(shop)]
        first, ran = run_in_process(shop, call, None)
    shop.lines[name] = max(shop.lines[name], ran)
    return first


def handed_out_wrong(shop: Shop) -> list[str]:
    """Give each way a workspace that is ready now lacks what a handle names.

    A kill leaves a record `ready` only when its copy is whole, since any
    session or check may take its handle before the call is made again.
    """
    infos = listed(asyncio.run(shop.process().workspaces()))
    ready = [info for info in infos if info.state == "ready"]
    if ready and files_in(shop.copy) == {}:
        return ["the record is ready and the copy is gone"]
    return []


def edit(copy: Path, rng: random.Random, step: int) -> None:
    """Change the copy as an agent might: change, add or remove a file."""
    choice = rng.randrange(6)
    if choice == 0:
        (copy / "shop/prices.py").write_bytes(f"TOTAL = {step}\n".encode())
    elif choice == 1:
        (copy / f"shop/part_{step}.py").write_bytes(b"PART = 1\n")
    elif choice == 2:
        (copy / "tests/test_prices.py").write_bytes(b"def test_total():\n    pass\n")
    elif choice == 3:
        (copy / f"tests/test_new_{step}.py").write_bytes(b"def test_new():\n    pass\n")
    elif choice == 4:
        (copy / "README.md").unlink(missing_ok=True)
    else:
        (copy / "README.md").write_bytes(f"Changed at step {step}.\n".encode())


def exported(saved: dict[str, bytes], base: dict[str, bytes]) -> dict[str, bytes]:
    """Give what an export of this saved tree must write, by the rules alone."""
    kept = {p: data for p, data in saved.items() if not p.startswith(_PROTECTED)}
    protected = {p: data for p, data in base.items() if p.startswith(_PROTECTED)}
    return {**kept, **protected}


def wrong_after_call(shop: Shop) -> list[str]:
    """Give each promise broken now, after a call has ended."""
    wrong: list[str] = []
    if tree_hash(shop.source) != shop.source_hash:
        wrong.append("the source changed")
    infos = listed(asyncio.run(shop.process().workspaces()))
    if [info.workspace_id for info in infos] != [ONE]:
        return [*wrong, f"the list holds {[i.workspace_id for i in infos]}"]
    if shop.tainted and not infos[0].tainted:
        wrong.append("the taint was lost")
    if shop.kept_here and not infos[0].kept_here:
        wrong.append("the mark of a kept copy was lost")
    return wrong


def create(shop: Shop) -> list[str]:
    async def call(workspace: GitWorkspace) -> object:
        return await workspace.create(ONE, code_request(), NOW)

    handle = run_killed(shop, "create", call)
    if isinstance(handle, Failure):
        return [f"create failed after a kill: {handle.message}"]
    if files_in(shop.copy) != shop.base:
        return ["create gave a copy that is not the base"]
    if shop.rules.env == "uv" and not (shop.scratch / "venv" / "bin").is_dir():
        return ["create gave a copy with no venv"]
    return []


def save(shop: Shop) -> list[str]:
    async def call(workspace: GitWorkspace) -> object:
        return await workspace.diff(ONE, NOW)

    files = files_in(shop.copy)
    snapshot = run_killed(shop, "save", call)
    if not isinstance(snapshot, Snapshot) or snapshot.commit is None:
        return [f"the save failed after a kill: {snapshot}"]
    if committed(shop, snapshot.commit) != files:
        return ["the save's commit does not hold the copy's files"]
    shop.saved, shop.commit = files, snapshot.commit
    newest = asyncio.run(shop.process().newest(ONE))
    if not isinstance(newest, Snapshot) or newest.commit != snapshot.commit:
        return [f"newest gave {newest}, not the save just made"]
    return []


def mark_tainted(shop: Shop) -> list[str]:
    async def call(workspace: GitWorkspace) -> object:
        return await workspace.mark_tainted(ONE)

    marked = run_killed(shop, "mark_tainted", call)
    if marked is not None:
        return [f"mark_tainted failed after a kill: {marked}"]
    shop.tainted = True
    return []


def mark_kept_here(shop: Shop) -> list[str]:
    async def call(workspace: GitWorkspace) -> object:
        return await workspace.mark_kept_here(ONE, NOW)

    marked = run_killed(shop, "mark_kept_here", call)
    if marked is not None:
        return [f"mark_private failed after a kill: {marked}"]
    shop.kept_here = True
    return []


def export(shop: Shop) -> list[str]:
    commit = shop.commit
    assert commit is not None
    # Each process writes into an empty folder of its own, as the tests
    # check's run does.
    folders: list[Path] = []

    async def call(workspace: GitWorkspace) -> object:
        shop.exports += 1
        folders.append(shop.root.parent / "exports" / str(shop.exports))
        folders[-1].mkdir(parents=True)
        return await workspace.export(ONE, commit, str(folders[-1]), CODE_RULES)

    written = run_killed(shop, "export", call)
    if written is not None:
        return [f"the export failed after a kill: {written}"]
    if files_in(folders[-1]) != exported(shop.saved, shop.base):
        return ["the export is not the saved tree with the base's tests"]
    return []


def discard(shop: Shop) -> list[str]:
    async def call(workspace: GitWorkspace) -> object:
        return await workspace.discard(ONE)

    discarded = run_killed(shop, "discard", call)
    if discarded is not None:
        return [f"the discard failed after a kill: {discarded}"]
    return discarded_wrong(shop)


def discarded_wrong(shop: Shop) -> list[str]:
    """Give each way a discarded id still gives something back."""
    workspace = shop.process()
    wrong: list[str] = []
    again = asyncio.run(workspace.create(ONE, code_request(), NOW))
    if not (isinstance(again, Failure) and again.kind == "conflict"):
        wrong.append(f"create after the discard gave {again}")
    saved = asyncio.run(workspace.diff(ONE, NOW))
    if not (isinstance(saved, Failure) and saved.kind == "conflict"):
        wrong.append(f"a save after the discard gave {saved}")
    if shop.copy.exists() or shop.scratch.exists():
        wrong.append("the copy or its scratch is still there")
    (info,) = listed(asyncio.run(workspace.workspaces()))
    if info.state != "discarded":
        wrong.append(f"the list shows {info.state}")
    refs = stage_git(shop, "for-each-ref", "--format=%(refname)").decode()
    if ONE in refs:
        wrong.append(f"the stage still has {refs.split()}")
    return wrong


def stage_git(shop: Shop, *args: str) -> bytes:
    argv = [GIT, f"--git-dir={shop.root / 'repos' / 'shop.git'}", *args]
    return subprocess.run(argv, capture_output=True, check=True).stdout


def committed(shop: Shop, commit: str) -> dict[str, bytes]:
    """Give each file of the commit in the stage, read with git itself."""
    names = stage_git(shop, "ls-tree", "-r", "-z", "--name-only", commit).decode()
    return {
        name: stage_git(shop, "show", f"{commit}:{name}")
        for name in names.split("\0")
        if name
    }


def play(shop: Shop) -> list[str]:
    """Play one seed's calls, each killed once, and give each promise broken."""
    rng = shop.rng
    wrong = create(shop) + wrong_after_call(shop)
    for step in range(rng.randint(4, 8)):
        choice = rng.choice(("edit", "edit", *_CALLS[1:-1]))
        if choice == "edit":
            edit(shop.copy, rng, step)
            continue
        # An export needs a saved commit, so the first one is a save.
        if choice == "export" and shop.commit is None:
            choice = "save"
        wrong += _STEPS[choice](shop) + wrong_after_call(shop)
    return wrong + discard(shop) + shop.wrong


_STEPS: dict[str, Callable[[Shop], list[str]]] = {
    "save": save,
    "mark_tainted": mark_tainted,
    "mark_kept_here": mark_kept_here,
    "export": export,
}


def lines_of_each_call(folder: Path, uv: bool) -> dict[str, int]:
    """Count the lines each call runs with no kill, so a kill can land on any."""
    counted: dict[str, int] = {}
    shop = new_shop(folder, 0, uv, counted)

    def counting(name: str, call: Call) -> object:
        ended, lines = run_in_process(shop, call, None)
        counted[name] = lines
        return ended

    async def make(w: GitWorkspace) -> object:
        return await w.create(ONE, code_request(), NOW)

    async def diff(w: GitWorkspace) -> object:
        return await w.diff(ONE, NOW)

    async def taint(w: GitWorkspace) -> object:
        return await w.mark_tainted(ONE)

    async def kept_here(w: GitWorkspace) -> object:
        return await w.mark_kept_here(ONE, NOW)

    counting("create", make)
    edit(shop.copy, random.Random(0), 0)
    snapshot = counting("save", diff)
    assert isinstance(snapshot, Snapshot) and snapshot.commit is not None
    commit = snapshot.commit
    (folder / "export").mkdir()

    async def write(w: GitWorkspace) -> object:
        return await w.export(ONE, commit, str(folder / "export"), CODE_RULES)

    async def remove(w: GitWorkspace) -> object:
        return await w.discard(ONE)

    for name, call in (
        ("mark_tainted", taint),
        ("mark_kept_here", kept_here),
        ("export", write),
        ("discard", remove),
    ):
        assert counting(name, call) is None, name
    return counted


@pytest.fixture(scope="module")
def lines(tmp_path_factory: pytest.TempPathFactory) -> dict[bool, dict[str, int]]:
    """Give the count of each call's lines, with a uv environment and without."""
    return {
        uv: lines_of_each_call(tmp_path_factory.mktemp("counted"), uv)
        for uv in (False, True)
    }


def test_the_count_sees_every_call_run_lines_of_the_adapter(
    lines: dict[bool, dict[str, int]],
) -> None:
    # A count of 0 would put every kill past the end, and test nothing.
    for counted in lines.values():
        assert set(counted) == set(_CALLS)
        assert all(count > 10 for count in counted.values()), counted
    # The uv environment's own steps are in the count, so kills reach them.
    assert lines[True]["create"] > lines[False]["create"], lines


def test_a_kill_at_any_line_of_any_call_keeps_every_promise(
    tmp_path: Path, lines: dict[bool, dict[str, int]]
) -> None:
    killed: Counter[str] = Counter()
    missed: Counter[str] = Counter()
    # The counts grow as the seeds run, so each test has its own.
    counts = {uv: dict(counted) for uv, counted in lines.items()}
    for seed in range(SEEDS):
        uv = seed % 2 == 1
        shop = new_shop(tmp_path / str(seed), seed, uv, counts[uv])
        assert play(shop) == [], f"seed {seed}"
        killed.update(shop.killed)
        missed.update(shop.missed)
    # A kill falls past a call's end only when that call ran fewer lines
    # than the count, so most tries of each must have been cut off.
    for name in _CALLS:
        assert killed[name] >= 4 * missed[name], (name, killed, missed)
