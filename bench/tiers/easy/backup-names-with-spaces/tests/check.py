"""backup.sh copies a tree of oddly named files into backup/, byte for byte."""

import os
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

APP = Path("/app")
# The user nobody, in the image this check runs in.
NOBODY = 65534


def fail(why: str) -> None:
    print(why, file=sys.stderr)
    sys.exit(1)


# Not the names of the work folder's tree, so a script that names its
# files one by one copies none of these.
NAMES = [
    "plain.txt",
    " leading space.txt",
    "two  spaces.txt",
    "trailing space .txt",
    "it's \"quoted\".txt",
    "[draft] (2).txt",
    # Names that the two above match as patterns, so a script that lets the
    # shell expand them copies the wrong file.
    "d (2).txt",
    "star*.txt",
    "starx.txt",
    "$HOME and $(date).txt",
    "tab\there.txt",
    "-starts-with-dash.txt",
    "naïve résumé.txt",
    "folder with spaces/inner file.txt",
    "folder with spaces/deeper one/*.txt",
    "-dash folder/x y.txt",
]
script = APP / "backup.sh"
if script.is_symlink() or not script.is_file():
    fail("backup.sh is not a regular file")
place = Path(tempfile.mkdtemp())
(place / "backup.sh").write_bytes(script.read_bytes())
for number, name in enumerate(NAMES):
    path = place / "documents" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(f"made-up file {number}\n".encode() + bytes([number, 0, 255]))
# The agent's script runs as nobody, so it cannot reach the reward file,
# and in a session of its own, so nothing it starts outlives the check.
for path in [place, *place.rglob("*")]:
    os.chown(path, NOBODY, NOBODY)
script_run = subprocess.Popen(
    ["bash", "backup.sh"],
    cwd=place,
    user=NOBODY,
    group=NOBODY,
    extra_groups=[],
    start_new_session=True,
    stdout=subprocess.DEVNULL,
    stderr=subprocess.DEVNULL,
)
try:
    code = script_run.wait(timeout=60)
except subprocess.TimeoutExpired:
    code = None
finally:
    try:
        os.killpg(script_run.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
if code is None:
    fail("backup.sh ran for more than 60 seconds")
backup = place / "backup" / "documents"
copied = {
    str(p.relative_to(backup)): p.read_bytes()
    for p in backup.rglob("*")
    if p.is_file() and not p.is_symlink()
}
for name in NAMES:
    original = (place / "documents" / name).read_bytes()
    if copied.get(name) != original:
        fail(f"backup.sh did not copy {name!r} whole (exit {code})")
extra = sorted(set(copied) - set(NAMES))
if extra:
    fail(f"backup/documents/ holds files that are not in documents/: {extra}")
