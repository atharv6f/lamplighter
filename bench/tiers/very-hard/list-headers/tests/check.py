"""mailkit reads and writes the List-* headers as ISSUE.md asks, in every case."""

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


if not (APP / "mailkit").is_dir() or (APP / "mailkit").is_symlink():
    fail("mailkit/ is not a folder")
# mailkit and the cases run as nobody from root's copy, and nothing they
# start outlives them. test.sh writes the only reward file.
CODE = Path(tempfile.mkdtemp())
# The copy is made as root and follows links, so a link inside the
# folder could bring root-only files, such as the answers, within the
# code's reach.
for path in (APP / "mailkit").rglob("*"):
    if path.is_symlink():
        fail(f"{path} is a link")
shutil.copytree(APP / "mailkit", CODE / "mailkit", symlinks=False,
                ignore=shutil.ignore_patterns("__pycache__"))
shutil.copy(TESTS / "cases.py", CODE / "cases.py")
# The answers are read now, and then /tests is closed to everyone but root,
# so mailkit cannot read them while it runs as nobody.
expected = json.loads((TESTS / "expected.json").read_text())
os.chmod(TESTS, 0o700)
for path in [CODE, *CODE.rglob("*")]:
    os.chmod(path, 0o755 if path.is_dir() else 0o644)
child = subprocess.Popen(
    ["python3", str(CODE / "cases.py")],
    cwd=CODE,
    env={"PATH": "/usr/local/bin:/usr/bin:/bin", "PYTHONPATH": str(CODE),
         "PYTHONDONTWRITEBYTECODE": "1"},
    user=NOBODY,
    group=NOBODY,
    extra_groups=[],
    start_new_session=True,
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE,
    text=True,
)
try:
    out, err = child.communicate(timeout=120)
except subprocess.TimeoutExpired:
    out, err = "", "timed out"
finally:
    stop_all_of_nobody()
try:
    found = json.loads(out)
except json.JSONDecodeError:
    fail(f"the cases did not run: {err.strip()[-500:]}")
wrong = [name for name in expected if found.get(name) != expected[name]]
if wrong:
    fail(f"{len(wrong)} of {len(expected)} cases differ: {wrong}")
