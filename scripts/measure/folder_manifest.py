"""The manifest of a folder: each path below it, with its kind, mode and content."""

import hashlib
import os
import stat
from pathlib import Path

type Manifest = dict[str, tuple[str, int, str]]


def manifest(folder: Path) -> Manifest:
    """Give each path below `folder`, relative to it, as (kind, mode, content).

    The content is a file's SHA-256, a link's target, or empty for a
    folder. Two manifests are equal only when every path, mode and byte is.
    """
    found: Manifest = {}
    for top, folders, files in os.walk(folder):
        for name in [*folders, *files]:
            path = Path(top) / name
            info = path.lstat()
            mode = stat.S_IMODE(info.st_mode)
            where = str(path.relative_to(folder))
            if stat.S_ISLNK(info.st_mode):
                found[where] = ("link", mode, os.readlink(path))
            elif stat.S_ISDIR(info.st_mode):
                found[where] = ("folder", mode, "")
            else:
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                found[where] = ("file", mode, digest)
    return found


def differences(before: Manifest, after: Manifest) -> list[str]:
    """Name each path that was added, removed or changed, in order."""
    named: list[str] = []
    for path in sorted(before.keys() | after.keys()):
        if path not in after:
            named.append(f"removed {path}")
        elif path not in before:
            named.append(f"added {path}")
        elif before[path] != after[path]:
            named.append(f"changed {path}")
    return named
