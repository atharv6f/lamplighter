"""Writes a settings file whose store and folders all lie in one new folder.

A measurement runs the real commands on it, so nothing it does reaches
your store, your work folder or your own folder. The models, routes and
limits are those of the repo's `lamplighter.toml`.
"""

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


def own_settings(root: Path, rules: str = ALLOW_COMMANDS) -> Own:
    """Write the settings in `root/settings`, make the folders, and give them.

    `rules` is settings text added at the end, such as policy rules. The
    settings sit in a folder of their own, since the policy refuses every
    change to the settings' folder and the work folder must not lie in it.
    """
    # The settings refuse a folder reached through a symbolic link, and on
    # a Mac the temporary folder is one: /var is a link to /private/var.
    root = root.resolve()
    text = SETTINGS.read_text()
    for line, name in _FOLDER_LINES:
        if text.count(line) != 1:
            raise SystemExit(f"lamplighter.toml no longer holds the line {line}")
        folder = root / name
        folder.mkdir(mode=0o700)
        key = line.split(" = ")[0]
        text = text.replace(line, f'{key} = "{folder}"')
    (root / "settings").mkdir(mode=0o700)
    settings = root / "settings" / "lamplighter.toml"
    settings.write_text(text + rules)
    return Own(root, settings, root / "store", root / "work")
