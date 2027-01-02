"""The two programs that start the packed Python, built and run from a made-up app.

They are built with this machine's own Python, so the tests run on Linux too.
"""

import json
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path

import pytest

from scripts.pack.service_folder import LIBRARY, PACKAGES, Sources, Version, lay_out

REPO_ROOT = Path(__file__).resolve().parents[1]
FRONT = REPO_ROOT / "mac" / "Front"
NUMBER = 9
# Says what the program it runs in was given.
MADE_UP_MAIN = """
import json, os, signal, sys

def main():
    print(json.dumps({
        "words": sys.argv[1:], "path": sys.path, "flags": sys.flags.isolated,
        "utf8": sys.flags.utf8_mode, "program": sys.executable,
        "writes": not sys.dont_write_bytecode,
        "stop": signal.getsignal(signal.SIGINT) is signal.default_int_handler,
    }))
    return 3
"""
MADE_UP_TOKEN = "import sys\nprint(__name__, sys.argv[1:], sys.stdin.read())\n"


@pytest.fixture(scope="module")
def contents(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """An app with made-up code in it, and the two real programs."""
    folder = tmp_path_factory.mktemp("made")
    code = folder / "repository" / "src" / "lamplighter"
    (code / "app").mkdir(parents=True)
    (code / "__init__.py").touch()
    (code / "app" / "__init__.py").touch()
    (code / "app" / "main.py").write_text(MADE_UP_MAIN)
    (code / "adapters" / "git_remote").mkdir(parents=True)
    (code / "adapters" / "git_remote" / "credential_helper.py").write_text(
        MADE_UP_TOKEN
    )
    # The real one, so a file the service reads from it can't be missing here.
    (folder / "repository" / "bench").symlink_to(REPO_ROOT / "bench")
    (folder / "repository" / "lamplighter.toml").write_text("models=[]\nroutes=[]\n")
    (folder / "packages").mkdir()
    made = folder / "Made Up.app" / "Contents"
    sources = Sources(Path(sys.base_prefix), folder / "packages", folder / "repository")
    lay_out(made / "Resources" / "service", sources, Version("1.5", NUMBER, "a" * 40))
    (made / "Helpers").mkdir()
    _build(made, "lamplighter", "lamplighter.c", "trial_start.c", "packed_python.c")
    _build(made, "lamplighter-python", "lamplighter_python.c", "packed_python.c")
    return made


def _build(contents: Path, name: str, *files: str) -> None:
    library = Path(sys.base_prefix) / "lib"
    subprocess.run(
        [
            *("cc", "-Wall", "-Wextra", "-Werror", f"-DBUILD_NUMBER={NUMBER}"),
            *("-isystem", sysconfig.get_paths()["include"]),
            *(str(FRONT / file) for file in files),
            *(f"-L{library}", "-lpython3.13", f"-Wl,-rpath,{library}"),
            *("-o", str(contents / "Helpers" / name)),
        ],
        check=True,
    )


def started(
    contents: Path, name: str, *words: str, typed: str = "", **more: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(contents / "Helpers" / name), *words],
        input=typed,
        env={"HOME": str(contents.parent), **more},
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


def test_it_runs_our_code_with_the_words_it_was_given(contents: Path) -> None:
    done = started(contents, "lamplighter", "-c", "print('no')", "--help")
    said = json.loads(done.stdout)
    # Python's own options are words like any other, so it runs nothing else.
    assert said["words"] == ["-c", "print('no')", "--help"]
    assert done.returncode == 3
    assert (said["utf8"], said["writes"], said["stop"]) == (1, False, True)
    # The opener behind each wall is started with this one.
    assert said["program"] == str(contents / "Helpers" / "lamplighter-python")


def test_nothing_outside_the_app_can_put_code_into_it(
    contents: Path, tmp_path: Path
) -> None:
    (tmp_path / "json.py").write_text("raise SystemExit('taken over')")
    done = started(contents, "lamplighter", PYTHONPATH=str(tmp_path), PYTHONHOME="/no")
    said = json.loads(done.stdout)
    assert said["flags"] == 1
    inside = str(contents / "Resources" / "service" / LIBRARY.parent)
    assert said["path"]
    assert all(place.startswith(inside) for place in said["path"])


def test_the_app_works_from_another_place_and_through_a_link(
    contents: Path, tmp_path: Path
) -> None:
    moved = tmp_path / "moved" / "Contents"
    shutil.copytree(contents, moved, symlinks=True)
    link = tmp_path / "lamplighter"
    link.symlink_to(moved / "Helpers" / "lamplighter")
    done = subprocess.run([link], capture_output=True, text=True, check=False)
    assert all(str(moved) in place for place in json.loads(done.stdout)["path"])


def test_the_plain_python_runs_a_script_with_the_packages(
    contents: Path, tmp_path: Path
) -> None:
    script = tmp_path / "script.py"
    script.write_text("import sys, lamplighter\nprint(sys.argv, lamplighter.__file__)")
    done = started(contents, "lamplighter-python", str(script), "word")
    package = contents / "Resources" / "service" / PACKAGES / "lamplighter"
    assert done.stdout == f"{[str(script), 'word']} {package / '__init__.py'}\n"


def test_git_is_answered_by_our_script_and_no_other(contents: Path) -> None:
    done = started(contents, "lamplighter", "git-token", "7", "get", typed="host=x")
    assert done.stdout == "__main__ ['7', 'get'] host=x\n"


def test_the_agent_runs_the_service_and_writes_to_its_own_log(contents: Path) -> None:
    (contents.parent / "Library" / "Logs").mkdir(parents=True)
    done = started(contents, "lamplighter", "agent")
    assert (done.stdout, done.returncode) == ("", 3)
    log = contents.parent / "Library" / "Logs" / "Lamplighter" / "service.out.log"
    assert json.loads(log.read_text())["words"] == ["service", "run"]
    assert log.stat().st_mode & 0o077 == 0


def test_an_agent_out_of_starts_ends_well_and_runs_nothing(contents: Path) -> None:
    state = contents.parent / "Library" / "Application Support" / "Lamplighter"
    state.mkdir(parents=True)
    (state / "accepted").write_text("8\n")
    (state / "trial").write_text("9 3\n")
    log = contents.parent / "Library" / "Logs" / "Lamplighter" / "service.out.log"
    log.unlink(missing_ok=True)
    done = started(contents, "lamplighter", "agent")
    # An exit that isn't 0 is one macOS would start again for ever. On a Mac the
    # program turns into `open` here, which can't open a made-up app.
    assert sys.platform == "darwin" or done.returncode == 0
    assert '"words"' not in (log.read_text() if log.exists() else "")
