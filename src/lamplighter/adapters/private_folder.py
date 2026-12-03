"""Makes a folder, and each missing folder above it, open to you alone.

Shared by the adapters whose first write can come before the store folder
exists, as `lamplighter config use` does on a new Mac. It implements no
port.
"""

from pathlib import Path


def make_private_folder(folder: Path) -> None:
    """Make `folder` and each missing folder above it with mode 0700.

    `Path.mkdir` with `parents` makes the folders above with the default
    mode, which the usual umask leaves readable by every user of the Mac,
    and the store folder above holds your messages. A folder that already
    exists is left as it is. Raises OSError as `mkdir` does.
    """
    missing: list[Path] = []
    walked = folder
    while not walked.exists():
        missing.append(walked)
        walked = walked.parent
    for each in reversed(missing):
        each.mkdir(mode=0o700, exist_ok=True)
