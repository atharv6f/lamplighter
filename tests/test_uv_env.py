"""A copy's uv environment: filled once per lock, then synced offline in its wall."""

import asyncio
import base64
import dataclasses
import hashlib
import json
import os
import stat
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters import FakeWallProcesses, SystemClock
from lamplighter.adapters.git_remote import GitRemote, script_helper
from lamplighter.adapters.git_workspace import GitRepo, GitWorkspace
from lamplighter.adapters.git_workspace.uv_env import (
    exclude_lines,
    made_in,
    stamp_of,
)
from lamplighter.adapters.in_memory import MadeUpRepo
from lamplighter.ports import (
    Command,
    CopyWall,
    ExecResult,
    Failure,
    FrozenPath,
    JsonObject,
    PullHeads,
)
from tests.child_env import given_env
from tests.contract.remotes import remote_with_a_pull
from tests.contract.workspaces import GIT, UV, made_up_source
from tests.direct_executor import DirectExecutor
from tests.github_sign_in import no_fetch, signed_out
from tests.workspace_kit import (
    CODE_RULES,
    LATER,
    NOW,
    code_request,
    failed,
    made,
    review_request,
    run,
    saved,
)

ONE = "w" + "1" * 16
TWO = "w" + "2" * 16
PATH = os.environ.get("PATH", "/usr/bin:/bin")
# A project with no packages, so neither a fill nor a sync needs the network.
PYPROJECT = (
    b'[project]\nname = "shop"\nversion = "0.1.0"\nrequires-python = ">=3.10"\n'
    b"dependencies = []\n\n[tool.uv]\npackage = false\n"
)
LOCK = b'version = 1\nrequires-python = ">=3.10"\n# made up\n'
UV_RULES = dataclasses.replace(CODE_RULES, env="uv")
type Files = dict[str, bytes]
MAIN_INPUTS = {"uv.lock": LOCK, "pyproject.toml": PYPROJECT, ".python-version": None}


# A stand-in for uv: it writes down each call, and makes the venv a sync names.
STAND_IN = """#!{python}
import json, os, sys
with open({log!r}, "a") as log:
    log.write(json.dumps({{"argv": sys.argv[1:], "cwd": os.getcwd(),
                          "env": dict(os.environ)}}) + "\\n")
syncing = "--offline" in sys.argv
venv_bin = os.path.join(os.environ["UV_PROJECT_ENVIRONMENT"], "bin")
if syncing:
    # A sync that fails part way leaves part of a venv behind.
    os.makedirs(venv_bin, exist_ok=True)
if os.path.exists({fail!r}) or (syncing and os.path.exists({fail!r} + "-sync")):
    print("a made-up uv failure")
    sys.exit(2)
os.makedirs(venv_bin, exist_ok=True)
if syncing:
    # As setuptools' editable install does, beside the code.
    os.makedirs("shop.egg-info", exist_ok=True)
    with open("shop.egg-info/PKG-INFO", "w") as made:
        made.write("Name: shop\\n")
"""


class RecordingWall:
    """A wall with no wall that writes down each command it runs."""

    def __init__(self, wall: CopyWall, ran: list[tuple[CopyWall, Command]]) -> None:
        self._inner = DirectExecutor(Path(wall.work), SystemClock())
        self._wall = wall
        self._ran = ran

    async def run(self, command: Command) -> ExecResult | Failure:
        self._ran.append((self._wall, command))
        return await self._inner.run(command)

    def wall(self) -> JsonObject:
        return {"adapter": "recording"}

    def kill_all(self) -> None:
        self._inner.kill_all()


class UvShop:
    """A shop whose env is uv, with a workspace that runs the stand-in or real uv."""

    def __init__(
        self, tmp_path: Path, uv: str | None = None, main: Files | None = None
    ) -> None:
        self.tmp = tmp_path
        main = main or {
            "pyproject.toml": PYPROJECT,
            "uv.lock": LOCK,
            "shop.py": b"X = 1\n",
        }
        relocked = {**main, "uv.lock": main["uv.lock"] + b"# a package more\n"}
        # The build's requirements change, and the lock does not record them.
        rebuilt = {
            **main,
            "pyproject.toml": main["pyproject.toml"]
            + b'\n[build-system]\nrequires = ["setuptools", "setuptools-scm"]\n',
        }
        no_lock = {"pyproject.toml": PYPROJECT, "shop.py": b"X = 1\n"}
        folder_lock = {**no_lock, "uv.lock/inner": b"not a lock\n"}
        repo = MadeUpRepo(
            branches={
                "main": main,
                "relocked": relocked,
                "rebuilt": rebuilt,
                "no-lock": no_lock,
                "folder-lock": folder_lock,
            }
        )
        source = tmp_path / "sources" / "shop"
        made_up_source(source, repo)
        self.log = tmp_path / "uv-calls.jsonl"
        self.fail = tmp_path / "uv-fails"
        program = tmp_path / "uv"
        program.write_text(
            STAND_IN.format(
                python=sys.executable, log=str(self.log), fail=str(self.fail)
            )
        )
        program.chmod(stat.S_IRWXU)
        self.root = tmp_path / "workspaces"
        self.ran: list[tuple[CopyWall, Command]] = []
        settings = {"shop": GitRepo("shop", str(source), "main", UV_RULES)}
        self.processes = FakeWallProcesses()
        self.workspace = GitWorkspace(
            str(self.root),
            settings,
            GIT,
            uv or str(program),
            PATH,
            lambda wall: RecordingWall(wall, self.ran),
            self.processes,
            no_fetch,
        )

    def calls(self) -> list[dict[str, Any]]:
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def fills(self) -> list[dict[str, Any]]:
        return [c for c in self.calls() if c["argv"] == ["sync", "--frozen"]]


@pytest.fixture
def shop(tmp_path: Path) -> UvShop:
    return UvShop(tmp_path)


def test_a_create_fills_the_cache_from_the_base_outside_a_wall(shop: UvShop) -> None:
    made(run(shop.workspace.create(ONE, code_request(), NOW)))
    (fill,) = shop.fills()
    place = shop.root / "checks" / "fill-shop"
    assert fill["cwd"] == str(place / "tree")
    env = fill["env"]
    assert env["UV_CACHE_DIR"] == str(shop.root / "cache" / "shop")
    assert env["UV_PROJECT_ENVIRONMENT"] == str(place / "venv")
    assert env["UV_PYTHON_DOWNLOADS"] == "never"
    # Nothing of the harness's own environment, and no offline switch.
    assert set(given_env(env)) - {"PWD", "SHLVL", "_"} == {
        "PATH",
        "HOME",
        "LC_ALL",
        "UV_CACHE_DIR",
        "UV_PROJECT_ENVIRONMENT",
        "UV_PYTHON_DOWNLOADS",
    }
    assert env["HOME"] == str(place / "home")
    assert not place.exists()
    stamp = (shop.root / "cache" / "shop" / "inputs.sha256").read_text()
    assert stamp == stamp_of(MAIN_INPUTS) + "\n"
    # The fill ran in no wall: the only uv a wall ran is the offline sync.
    in_walls = [c.argv for _, c in shop.ran if c.argv[0] == str(shop.tmp / "uv")]
    assert in_walls == [(str(shop.tmp / "uv"), "sync", "--frozen", "--offline")]


def test_a_second_create_on_the_same_lock_does_not_fill_again(shop: UvShop) -> None:
    made(run(shop.workspace.create(ONE, code_request(), NOW)))
    made(run(shop.workspace.create(TWO, code_request(), NOW)))
    assert len(shop.fills()) == 1


def test_a_base_with_another_lock_fills_again(shop: UvShop) -> None:
    made(run(shop.workspace.create(ONE, code_request(), NOW)))
    made(run(shop.workspace.create(TWO, code_request(base="relocked"), NOW)))
    assert len(shop.fills()) == 2


def test_the_sync_runs_offline_from_a_clone_in_a_wall_that_may_write_the_venv(
    shop: UvShop,
) -> None:
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    wall, command = shop.ran[-1]
    assert command.argv == (str(shop.tmp / "uv"), "sync", "--frozen", "--offline")
    assert command.cwd == handle.folder
    clone = f"{handle.scratch}/uv-cache"
    assert command.env["UV_CACHE_DIR"] == clone
    assert command.env["UV_OFFLINE"] == "1"
    assert command.env["UV_PROJECT_ENVIRONMENT"] == f"{handle.scratch}/venv"
    assert "UV_NO_CACHE" not in command.env
    venv = FrozenPath("folder", f"{handle.scratch}/venv")
    assert venv not in wall.frozen
    assert FrozenPath("folder", f"{handle.scratch}/.save-git") in wall.frozen
    assert Path(handle.scratch, "venv", "bin").is_dir()
    assert not Path(clone).exists()
    (sync,) = [c for c in shop.calls() if "--offline" in c["argv"]]
    assert sync["env"]["UV_CACHE_DIR"] == clone


def test_every_later_command_in_the_copy_gets_uv_with_no_cache_or_network(
    shop: UvShop,
) -> None:
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    run(shop.workspace.diff(ONE, NOW))
    _, save = shop.ran[-1]
    assert save.argv[0] == "/bin/bash"
    for key, value in {
        "UV_PROJECT_ENVIRONMENT": f"{handle.scratch}/venv",
        "UV_OFFLINE": "1",
        "UV_NO_CACHE": "1",
        "UV_PYTHON_DOWNLOADS": "never",
    }.items():
        assert save.env[key] == value


@pytest.mark.parametrize("base", ["no-lock", "folder-lock"])
def test_a_base_with_no_lock_file_is_refused_before_a_copy_is_made(
    shop: UvShop, base: str
) -> None:
    found = failed(run(shop.workspace.create(ONE, code_request(base=base), NOW)))
    assert (found.kind, found.message) == (
        "invalid_input",
        "The repository's env is uv and its base has no uv.lock.",
    )
    assert not (shop.root / "copies" / ONE).exists()
    assert shop.calls() == []


def test_a_failed_fill_leaves_no_stamp_and_is_tried_again(shop: UvShop) -> None:
    shop.fail.touch()
    found = failed(run(shop.workspace.create(ONE, code_request(), NOW)))
    assert found.kind == "unavailable"
    assert found.message == "The fill of the uv cache ended with 2."
    assert found.detail == {"output": "a made-up uv failure"}
    assert not (shop.root / "cache" / "shop" / "inputs.sha256").exists()
    assert not (shop.root / "copies" / ONE).exists()
    assert not (shop.root / "checks" / "fill-shop").exists()
    shop.fail.unlink()
    made(run(shop.workspace.create(ONE, code_request(), NOW)))
    assert len(shop.fills()) == 2


def test_a_failed_sync_makes_the_create_unavailable_and_leaves_no_copy(
    shop: UvShop,
) -> None:
    made(run(shop.workspace.create(ONE, code_request(), NOW)))
    Path(f"{shop.fail}-sync").touch()
    found = failed(run(shop.workspace.create(TWO, code_request(), NOW)))
    assert found.kind == "unavailable"
    assert found.detail == {"output": "a made-up uv failure"}
    assert not (shop.root / "copies" / TWO).exists()
    assert not (shop.root / "scratch" / TWO).exists()


def test_a_failed_sync_ends_what_it_left_before_the_copy_goes(
    shop: UvShop,
) -> None:
    made(run(shop.workspace.create(ONE, code_request(), NOW)))
    marker = str(shop.root / "walls" / TWO)
    shop.processes.start(marker)
    Path(f"{shop.fail}-sync").touch()
    failed(run(shop.workspace.create(TWO, code_request(), NOW)))
    assert marker not in shop.processes.running
    assert not (shop.root / "copies" / TWO).exists()


def test_a_failed_sync_that_leaves_a_process_running_keeps_the_copy(
    shop: UvShop,
) -> None:
    made(run(shop.workspace.create(ONE, code_request(), NOW)))
    marker = str(shop.root / "walls" / TWO)
    shop.processes.start(marker)
    shop.processes.undying.add(marker)
    Path(f"{shop.fail}-sync").touch()
    found = failed(run(shop.workspace.create(TWO, code_request(), NOW)))
    assert found.detail == {"output": "a made-up uv failure"}
    assert found.message.endswith(
        f"Processes behind the wall of {marker} are still running."
    )
    # Kept, so the next create ends them again before it removes it.
    assert (shop.root / "copies" / TWO).is_dir()
    assert os.path.lexists(marker)
    Path(f"{shop.fail}-sync").unlink()
    assert failed(run(shop.workspace.create(TWO, code_request(), NOW))).kind == (
        "unavailable"
    )
    shop.processes.undying.discard(marker)
    made(run(shop.workspace.create(TWO, code_request(), NOW)))


def made_up_wheel(folder: Path) -> None:
    """Write a wheel of a made-up package `helper`, with no network and no build."""
    files = {
        "helper/__init__.py": b"VALUE = 7\n",
        "helper-1.0.dist-info/METADATA": (
            b"Metadata-Version: 2.1\nName: helper\nVersion: 1.0\n"
        ),
        "helper-1.0.dist-info/WHEEL": (
            b"Wheel-Version: 1.0\nGenerator: made-up\n"
            b"Root-Is-Purelib: true\nTag: py3-none-any\n"
        ),
    }
    record = [
        f"{path},sha256={_digest(data)},{len(data)}" for path, data in files.items()
    ]
    record.append("helper-1.0.dist-info/RECORD,,")
    files["helper-1.0.dist-info/RECORD"] = ("\n".join(record) + "\n").encode()
    folder.mkdir()
    with zipfile.ZipFile(folder / "helper-1.0-py3-none-any.whl", "w") as wheel:
        for path, data in files.items():
            wheel.writestr(path, data)


def _digest(data: bytes) -> str:
    raw = base64.urlsafe_b64encode(hashlib.sha256(data).digest())
    return raw.rstrip(b"=").decode()


def test_real_uv_syncs_a_copy_offline_from_the_clone_of_the_filled_cache(
    tmp_path: Path,
) -> None:
    wheels = tmp_path / "wheels"
    made_up_wheel(wheels)
    pyproject = (
        PYPROJECT.replace(b"dependencies = []", b'dependencies = ["helper"]')
        + f'no-index = true\nfind-links = ["{wheels}"]\n'.encode()
    )
    project = tmp_path / "lock-maker"
    project.mkdir()
    (project / "pyproject.toml").write_bytes(pyproject)
    subprocess.run(
        [UV, "lock", "--offline", "--project", str(project)],
        env={
            "PATH": PATH,
            "HOME": str(tmp_path),
            "UV_PYTHON_DOWNLOADS": "never",
            "UV_CACHE_DIR": str(tmp_path / "lock-cache"),
        },
        check=True,
        capture_output=True,
    )
    main = {
        "pyproject.toml": pyproject,
        "uv.lock": (project / "uv.lock").read_bytes(),
        "shop.py": b"X = 1\n",
    }
    real = UvShop(tmp_path / "real", uv=UV, main=main)
    made(run(real.workspace.create(ONE, code_request(), NOW)))
    # The wheel is gone, so the second copy's packages can come only from
    # its clone of the cache the first create filled.
    (wheels / "helper-1.0-py3-none-any.whl").unlink()
    handle = made(run(real.workspace.create(TWO, code_request(), NOW)))
    python = Path(handle.scratch, "venv", "bin", "python")
    ran = subprocess.run(
        [str(python), "-c", "import helper, sys; print(helper.VALUE, sys.prefix)"],
        capture_output=True,
        check=True,
    )
    assert ran.stdout.decode().split() == ["7", str(Path(handle.scratch, "venv"))]


def test_a_base_whose_build_needs_change_fills_again(shop: UvShop) -> None:
    made(run(shop.workspace.create(ONE, code_request(), NOW)))
    made(run(shop.workspace.create(TWO, code_request(base="rebuilt"), NOW)))
    assert len(shop.fills()) == 2


def test_a_failed_sync_makes_the_next_create_fill_again(shop: UvShop) -> None:
    made(run(shop.workspace.create(ONE, code_request(), NOW)))
    Path(f"{shop.fail}-sync").touch()
    found = failed(run(shop.workspace.create(TWO, code_request(), NOW)))
    assert found.message == (
        "The sync of the copy's venv ended with 2. The cache is filled again next time."
    )
    Path(f"{shop.fail}-sync").unlink()
    made(run(shop.workspace.create(TWO, code_request(), NOW)))
    assert len(shop.fills()) == 2


def test_what_the_sync_wrote_in_the_copy_is_in_no_snapshot(shop: UvShop) -> None:
    handle = made(run(shop.workspace.create(ONE, code_request(), NOW)))
    assert Path(handle.folder, "shop.egg-info", "PKG-INFO").exists()
    assert saved(run(shop.workspace.diff(ONE, LATER))).files == ()
    Path(handle.folder, "shop.py").write_bytes(b"X = 2\n")
    Path(handle.folder, "notes.txt").write_bytes(b"made by the agent\n")
    snapshot = saved(run(shop.workspace.diff(ONE, LATER)))
    assert [f.path for f in snapshot.files] == ["notes.txt", "shop.py"]


def test_two_creates_at_once_fill_the_cache_once(shop: UvShop) -> None:
    async def both() -> None:
        await asyncio.gather(
            shop.workspace.create(ONE, code_request(), NOW),
            shop.workspace.create(TWO, code_request(), NOW),
        )

    asyncio.run(both())
    assert len(shop.fills()) == 1
    assert len([c for c in shop.calls() if "--offline" in c["argv"]]) == 2


def test_only_new_paths_are_found_and_each_new_folder_stands_for_its_files(
    tmp_path: Path,
) -> None:
    for path in ("src/shop/a.py", "src/shop.egg-info/PKG-INFO", "build/lib/x", "t"):
        Path(tmp_path, path).parent.mkdir(parents=True, exist_ok=True)
        Path(tmp_path, path).write_text("x")
    Path(tmp_path, ".git").mkdir()
    tracked = ["src", "src/shop", "src/shop/a.py", "t"]
    assert made_in(str(tmp_path), tracked) == ["build", "src/shop.egg-info"]


def test_an_exclude_line_names_its_path_and_no_other() -> None:
    lines = exclude_lines(["a*b", "#c", "d ", "e\nf", "x/[y]"])
    assert lines == "/a\\*b\n/\\#c\n/d\\ \n/x/\\[y\\]\n"


def fetched_pull(shop: UvShop, origin: Path, workspace_id: str) -> PullHeads:
    """Fetch pull request 4 of `origin` for `workspace_id`, a branch of the shop."""
    remote = GitRemote(
        str(shop.root),
        {"shop": origin.as_uri()},
        GIT,
        PATH,
        script_helper(sys.executable),
        signed_out,
    )
    heads = run(remote.fetch_pull("shop", 4, "main", workspace_id))
    assert isinstance(heads, PullHeads) and heads.head_is_own
    return heads


def test_a_review_of_your_own_branch_keeps_its_new_files_in_the_snapshot(
    shop: UvShop, tmp_path: Path
) -> None:
    main = {"pyproject.toml": PYPROJECT, "uv.lock": LOCK, "shop.py": b"X = 1\n"}
    head = {**main, "extra.py": b"Y = 2\n"}
    heads = fetched_pull(shop, remote_with_a_pull(tmp_path, main, head), ONE)
    handle = made(run(shop.workspace.create(ONE, review_request(heads, 4), NOW)))
    # What the sync wrote is left out; the pull request's own file is not.
    assert Path(handle.folder, "shop.egg-info", "PKG-INFO").exists()
    snapshot = saved(run(shop.workspace.diff(ONE, LATER)))
    assert [f.path for f in snapshot.files] == ["extra.py"]


def test_a_review_whose_own_lock_fails_to_sync_is_made_with_no_venv(
    shop: UvShop, tmp_path: Path
) -> None:
    main = {"pyproject.toml": PYPROJECT, "uv.lock": LOCK, "shop.py": b"X = 1\n"}
    head = {**main, "uv.lock": LOCK + b"# a package the cache lacks\n"}
    heads = fetched_pull(shop, remote_with_a_pull(tmp_path, main, head), ONE)
    Path(f"{shop.fail}-sync").touch()
    handle = made(run(shop.workspace.create(ONE, review_request(heads, 4), NOW)))
    assert not Path(handle.scratch, "venv").exists()
    # The cache is right for the base, so it is kept: the next copy of
    # main syncs from it with no new fill.
    Path(f"{shop.fail}-sync").unlink()
    made(run(shop.workspace.create(TWO, code_request(), NOW)))
    assert len(shop.fills()) == 1


def test_a_review_whose_build_fails_is_made_with_no_venv(
    shop: UvShop, tmp_path: Path
) -> None:
    # The lock is the base's, so the stamps alone would call for a refill.
    # The stand-in's sync fails as a build of this setup.py would, and a
    # refill could not help, so the cache is kept.
    main = {"pyproject.toml": PYPROJECT, "uv.lock": LOCK, "shop.py": b"X = 1\n"}
    head = {**main, "setup.py": b"this does not build\n"}
    heads = fetched_pull(shop, remote_with_a_pull(tmp_path, main, head), ONE)
    Path(f"{shop.fail}-sync").touch()
    handle = made(run(shop.workspace.create(ONE, review_request(heads, 4), NOW)))
    assert not Path(handle.scratch, "venv").exists()
    Path(f"{shop.fail}-sync").unlink()
    made(run(shop.workspace.create(TWO, code_request(), NOW)))
    assert len(shop.fills()) == 1
