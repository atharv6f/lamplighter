"""A new folder with a short path, for a store or a server with a socket in it."""

import os
import tempfile
from pathlib import Path


def short_folder() -> Path:
    """Make a new folder whose path leaves room for a socket's, and give its real path.

    A socket's path is at most 103 bytes on macOS, where the temp folder
    you are given is long, so the folder is made in /tmp. The tests wall
    lets a run write only its own folders and closes /tmp, so there the
    folder is made in the run's temp folder, which the wall keeps short.
    The path is resolved, since /tmp is a link on a Mac and the tool
    folders take no link.
    """
    try:
        made = tempfile.mkdtemp(prefix="ll", dir="/tmp")
    except PermissionError:
        made = tempfile.mkdtemp(prefix="ll")
    return Path(os.path.realpath(made))
