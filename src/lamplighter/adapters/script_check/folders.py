"""Removes the folders a check runs in, whatever modes the check left them."""

import logging
import os
import shutil
import stat
from pathlib import Path

_log = logging.getLogger(__name__)


def remove_folder(folder: Path, what: str) -> None:
    """Remove a folder of a check's, giving back the modes a check took off.

    A folder left behind is never read again, since each check and each
    case gets a new one, so a removal that still fails is logged as `what`
    and nothing else is changed.
    """
    try:
        shutil.rmtree(folder)
    except FileNotFoundError:
        return
    except OSError:
        try:
            _give_back_modes(folder)
            shutil.rmtree(folder)
        except OSError as error:
            _log.warning("%s was left: %s", what, error)


def _give_back_modes(folder: Path) -> None:
    """Give every folder in `folder` its owner's bits back, following no link.

    A check may take them off its own folders, and a folder without them
    cannot be emptied. Each folder is changed before the walk goes into it.
    """
    os.chmod(folder, stat.S_IRWXU)
    for _, names, _, handle in os.fwalk(folder):
        for name in names:
            found = os.stat(name, dir_fd=handle, follow_symlinks=False)
            if stat.S_ISDIR(found.st_mode):
                os.chmod(name, stat.S_IRWXU, dir_fd=handle)
