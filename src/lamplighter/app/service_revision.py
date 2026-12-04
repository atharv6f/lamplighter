"""The file that names the code revision the service runs, for `loop try` to read.

The gate's keep holds only at the code it was measured on, and the
service withdraws a candidate whose gate was at other code. So a try
measures at the service's revision, which this file says.
"""

from pathlib import Path

from lamplighter.adapters.drive import replace_flushed
from lamplighter.ports import Failure

SERVICE_REVISION_FILE = "service_revision"
_SOURCE = "ServiceRevision"


def write_service_revision(folder: Path, revision: str) -> Failure | None:
    """Save the revision this start of the service runs, as a whole new copy."""
    path = folder / SERVICE_REVISION_FILE
    try:
        replace_flushed(path, revision.encode("ascii"))
    except OSError as error:
        return Failure(
            kind="unavailable",
            effect="unknown",
            message=f"{path} could not be saved: {error.strerror}.",
            source=_SOURCE,
        )
    return None


def service_revision(folder: Path) -> str | Failure | None:
    """Give the revision the service last started on, or None with no file.

    The file is written whole at each start, so a kill cannot leave half
    of one. A file that cannot be read, or does not hold a revision, is a
    failure that says so.
    """
    path = folder / SERVICE_REVISION_FILE
    try:
        text = path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as error:
        return Failure(
            kind="unavailable",
            effect="none",
            message=f"{path} could not be read: {error.strerror}.",
            source=_SOURCE,
        )
    if not text or not text.isascii():
        return Failure(
            kind="invalid_input",
            effect="none",
            message=f"{path} does not hold a code revision.",
            source=_SOURCE,
        )
    return text.decode("ascii")
