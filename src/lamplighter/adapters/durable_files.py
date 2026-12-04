"""Writing a file and renaming in a folder so that a power cut cannot undo either."""

import os


def write_durably(path: str, data: bytes) -> None:
    """Write `data` to `path`, and wait until it is on the disk."""
    with open(path, "wb") as written:
        written.write(data)
        written.flush()
        os.fsync(written.fileno())


def sync_folder(path: str) -> None:
    """Make a rename in the folder durable, so a power cut cannot undo it."""
    folder = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)
