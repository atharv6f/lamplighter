"""A made-up `node` for the sign-in window: it notes how it was run and writes as told.

The window gives it a fixed environment, so it finds what to do in a
`plan.json` beside itself: `write` is the text to write into the path
after `--save-storage`, or None to end without opening it, `sleep` the
seconds to wait first, and `exit` its exit code. A SIGINT is noted in
`signals.txt`, and ends it with 130, as Playwright's own handler does.
"""

import json
import sys
from pathlib import Path
from typing import cast

_PROGRAM = """#!{python}
import json, os, signal, stat, sys, time
here = os.path.dirname(os.path.abspath(sys.argv[0]))
def interrupted(number, frame):
    with open(os.path.join(here, "signals.txt"), "a") as notes:
        notes.write("SIGINT\\n")
    sys.exit(130)
signal.signal(signal.SIGINT, interrupted)
with open(os.path.join(here, "plan.json")) as plan_file:
    plan = json.load(plan_file)
words = sys.argv[1:]
path = words[words.index("--save-storage") + 1]
folder = os.path.dirname(path)
seen = {{
    "words": words,
    "env": dict(os.environ),
    "fifo": stat.S_ISFIFO(os.stat(path).st_mode),
    "folder_mode": stat.S_IMODE(os.stat(folder).st_mode),
    "pipe_mode": stat.S_IMODE(os.stat(path).st_mode),
    "beside": sorted(os.listdir(folder)),
}}
with open(os.path.join(here, "seen.json"), "w") as notes:
    json.dump(seen, notes)
time.sleep(plan["sleep"])
if plan["write"] is not None:
    try:
        with open(path, "w") as pipe:
            pipe.write(plan["write"])
    except BrokenPipeError:
        pass
sys.exit(plan["exit"])
"""


def fake_node(
    folder: Path, write: str | None, sleep: float = 0.0, code: int = 0
) -> Path:
    """Write the program and its plan into `folder`, and give the program's path."""
    folder.mkdir(parents=True, exist_ok=True)
    program = folder / "node"
    program.write_text(_PROGRAM.format(python=sys.executable))
    program.chmod(0o755)
    plan = {"write": write, "sleep": sleep, "exit": code}
    (folder / "plan.json").write_text(json.dumps(plan))
    return program


def seen(folder: Path) -> dict[str, object]:
    """Give how the program was run, as it noted it."""
    return json.loads((folder / "seen.json").read_text())


def signals(folder: Path) -> list[str]:
    """Give the signals the program was sent, in order."""
    notes = folder / "signals.txt"
    return notes.read_text().split() if notes.exists() else []


def pipe_folder(folder: Path) -> Path:
    """Give the folder the window made for its pipe, as the program saw it."""
    words = cast(list[str], seen(folder)["words"])
    return Path(words[words.index("--save-storage") + 1]).parent
