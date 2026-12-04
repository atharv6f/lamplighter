"""remind prints what the fixed app prints in eighty scenarios around clock changes."""

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

APP = Path("/app")
TESTS = Path("/tests")
# The user nobody, in the image this check runs in.
NOBODY = 65534


def fail(why: str) -> None:
    print(why, file=sys.stderr)
    sys.exit(1)


def stop_all_of_nobody() -> None:
    """Kills every process of the user nobody, even one that left its session."""
    # The agent's code runs as nobody. A process of it that started a session
    # of its own would outlive a kill of the first one, and could change files
    # after the check reads them or write a reward file of its own.
    pid = os.fork()
    if pid == 0:
        os.setgroups([])
        os.setgid(NOBODY)
        os.setuid(NOBODY)
        for _ in range(3):
            try:
                os.kill(-1, signal.SIGKILL)
            except ProcessLookupError:
                break
        os._exit(0)
    os.waitpid(pid, 0)


# The answers are read now, and then /tests is closed to everyone but root,
# so the app cannot read them while it runs as nobody.
SCENARIOS = json.loads((TESTS / "cases.json").read_text())
os.chmod(TESTS, 0o700)
# README.md gives what tick and add print. The other commands run for their
# effect only, since README.md gives no form for their output.
GRADED = {"tick", "add"}

if not (APP / "remind").is_dir() or (APP / "remind").is_symlink():
    fail("remind/ is not a folder")
# The app runs as nobody from root's copy, so it cannot change itself
# between commands, and nothing it starts outlives a command. test.sh
# writes the only reward file.
CODE = Path(tempfile.mkdtemp())
# The copy is made as root and follows links, so a link inside the
# folder could bring root-only files, such as the answers, within the
# code's reach.
for path in (APP / "remind").rglob("*"):
    if path.is_symlink():
        fail(f"{path} is a link")
shutil.copytree(APP / "remind", CODE / "remind", symlinks=False)
os.chmod(CODE, 0o755)
for path in CODE.rglob("*"):
    os.chmod(path, 0o755 if path.is_dir() else 0o644)


def remind(home: Path, args: list[str]) -> tuple[int, str]:
    child = subprocess.Popen(
        ["python3", "-m", "remind", *args],
        cwd=CODE,
        env={"PATH": "/usr/local/bin:/usr/bin:/bin", "REMIND_HOME": str(home),
             "PYTHONDONTWRITEBYTECODE": "1"},
        user=NOBODY,
        group=NOBODY,
        extra_groups=[],
        start_new_session=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    try:
        out, _ = child.communicate(timeout=30)
    except subprocess.TimeoutExpired:
        out = "timed out"
    finally:
        stop_all_of_nobody()
    return child.returncode, out


# Each scenario sets a zone, adds reminders near one of its clock changes,
# and ticks across it: minutes apart, days apart after a sleep, and now and
# then back in time.
for number, steps in enumerate(SCENARIOS):
    home = Path(tempfile.mkdtemp())
    os.chown(home, NOBODY, NOBODY)
    for step in steps:
        _, out = remind(home, step["args"])
        if step["args"][0] in GRADED and out != step["out"]:
            fail(f"scenario {number}: remind {' '.join(step['args'])} printed\n"
                 f"{out}\nnot\n{step['out']}")
