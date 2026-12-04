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
# Kept here, so a script that moves documents/ away cannot change the answer.
WRITTEN = {name: f"made-up file {number}\n".encode() + bytes([number, 0, 255]) for number, name in enumerate(NAMES)}
for name, data in WRITTEN.items():
    path = place / "documents" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
# The agent's script runs as nobody, and nothing it starts outlives it.
# test.sh writes the only reward file.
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
    stop_all_of_nobody()
if code is None:
    fail("backup.sh ran for more than 60 seconds")
backup = place / "backup" / "documents"
# A link anywhere in the backup would point at the originals rather than
# hold copies of them.
for folder in (place / "backup", backup):
    if folder.is_symlink():
        fail(f"{folder.relative_to(place)} is a link, not a copy")
copied = {}
for folder, dirs, files in os.walk(backup):
    for name in dirs + files:
        path = Path(folder) / name
        if path.is_symlink():
            fail(f"{path.relative_to(place)} is a link, not a copy")
        if path.is_file():
            copied[str(path.relative_to(backup))] = path.read_bytes()
for name, data in WRITTEN.items():
    if copied.get(name) != data:
        fail(f"backup.sh did not copy {name!r} whole (exit {code})")
    # A copy leaves the original where it was.
    original = place / "documents" / name
    linked = any(p.is_symlink() for p in [original, *original.parents])
    if linked or not original.is_file() or original.read_bytes() != data:
        fail(f"backup.sh did not leave documents/{name} as it was")
extra = sorted(set(copied) - set(NAMES))
if extra:
    fail(f"backup/documents/ holds files that are not in documents/: {extra}")
