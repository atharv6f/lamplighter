"""A made-up `node` for the sign-in window: it notes how it was run and writes as told.

The window gives it a fixed environment, so it finds what to do in a
`plan.json` beside itself: `write` is the text to write into the path
after `--save-storage`, or None to end without opening it, and `sleep`
the seconds to wait first.
"""

import json
import sys
from pathlib import Path

_PROGRAM = """#!{python}
import json, os, stat, sys, time
here = os.path.dirname(os.path.abspath(sys.argv[0]))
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
"""


def fake_node(folder: Path, write: str | None, sleep: float = 0.0) -> Path:
    """Write the program and its plan into `folder`, and give the program's path."""
    folder.mkdir(parents=True, exist_ok=True)
    program = folder / "node"
    program.write_text(_PROGRAM.format(python=sys.executable))
    program.chmod(0o755)
    plan = {"write": write, "sleep": sleep}
    (folder / "plan.json").write_text(json.dumps(plan))
    return program


def seen(folder: Path) -> dict[str, object]:
    """Give how the program was run, as it noted it."""
    return json.loads((folder / "seen.json").read_text())
