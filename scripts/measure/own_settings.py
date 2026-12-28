"""Writes a settings file whose store and folders all lie in one new folder.

A measurement runs the real commands on it, so nothing it does reaches
your store, your work folder or your own folder. The models and routes are
those of the repo's `lamplighter.toml`. The limits are the measurement's own:
nobody watches what it spends.
"""

import re
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).parents[2]
SETTINGS = REPO_ROOT / "lamplighter.toml"
# Each line of the repo's settings that names a folder of yours, and the
# folder of the measurement it is pointed at instead.
_FOLDER_LINES = (
    ('dir = "~/.lamplighter"', "store"),
    ('work_dir = "~/lamplighter-work"', "work"),
    ('scratch_dir = "~/Library/Caches/Lamplighter"', "scratch"),
    ('scratch_dir = "~/Library/Caches/Lamplighter-checks"', "check-scratch"),
    ('own_dir = "~/.config/lamplighter"', "own"),
)
# The spans of a measurement go under a project of their own, so they
# never mix with your runs' if your Phoenix is up.
_PHOENIX_LINE = 'phoenix_url = "http://127.0.0.1:6006"'
_PROJECT_LINE = (
    _PHOENIX_LINE,
    f'{_PHOENIX_LINE}\nproject = "lamplighter-measure"',
)
# What a measurement may use, put at the top of `[service]`.
LIMITS = """
daily_dollars = 3.0
daily_runs = 100
run_dollars = 1.0
run_seconds = 1_200
run_steps = 40
"""
# Every command runs without a question, so a measurement needs no one at
# the keyboard. The wall still holds each command in the work folder.
ALLOW_COMMANDS = """
[[policy.rules]]
id = "measured_commands"
decision = "allow"
tool = "shell"
"""


@dataclass(frozen=True, slots=True)
class Own:
    """The settings file and the folders it names, all inside `root`."""

    root: Path
    settings: Path
    store: Path
    work: Path


def replaced_once(text: str, line: str, new: str) -> str:
    """Put `new` in place of the one `line` of the repo's settings text.

    Stops the measurement when the line is not there exactly once, so a
    change to `lamplighter.toml` cannot leave a folder of yours in place.
    """
    if text.count(line) != 1:
        raise SystemExit(f"lamplighter.toml no longer holds the line {line}")
    return text.replace(line, new)


def without_coding(text: str) -> str:
    """Give the repo's settings `text` with no `[code]` table, which is its last.

    That table names the copies' folder in your home folder, which no
    measurement may reach.
    """
    kept, table = text.split("\n[code]\n")
    if re.search(r"^\[", table, flags=re.MULTILINE) is not None:
        raise SystemExit("lamplighter.toml holds a table after [code].")
    return kept


def own_settings(root: Path) -> Own:
    """Write the settings in `root/settings`, make the folders, and give them.

    The limits go into `[service]`, the rule that allows every command is
    added at the end, and coding is off: a measurement that codes adds a
    `[code]` of its own. The settings sit in a folder of their own, since the
    policy refuses every change to the settings' folder and the work folder
    must not lie in it.
    """
    # The settings refuse a folder reached through a symbolic link, and on
    # a Mac the temporary folder is one: /var is a link to /private/var.
    root = root.resolve()
    text = SETTINGS.read_text()
    for line, name in _FOLDER_LINES:
        folder = root / name
        folder.mkdir(mode=0o700)
        key = line.split(" = ")[0]
        text = replaced_once(text, line, f'{key} = "{folder}"')
    text = without_coding(replaced_once(text, *_PROJECT_LINE))
    text = replaced_once(text, "\n[service]\n", f"\n[service]{LIMITS}")
    (root / "settings").mkdir(mode=0o700)
    settings = root / "settings" / "lamplighter.toml"
    settings.write_text(text + ALLOW_COMMANDS)
    return Own(root, settings, root / "store", root / "work")
