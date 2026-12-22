"""The service's own log file: rotated, private, and scrubbed of every secret."""

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from types import TracebackType

from lamplighter.adapters.redacting import Redaction, ScrubbingFormatter
from lamplighter.app.config import Instance

# Under the home folder, where macOS keeps each program's logs.
LOG_FOLDER = Path("Library") / "Logs" / "Lamplighter-handtest"
LOG_FILE = "service.log"
# What Python itself writes before it dies, which launchd sends to a file.
OUT_FILE = "service.out.log"
MOST_BYTES = 5 * 1024 * 1024
OLD_FILES = 3
_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
# At info these log each request's URL, and a Bot API URL holds the token.
_QUIET = ("httpx", "httpcore")
_log = logging.getLogger(__name__)


def log_folder(instance: Instance) -> Path:
    """Give an instance's log folder under the home folder.

    Yours keeps the folder it always had, and the trial has one inside it.
    """
    return LOG_FOLDER if instance == "main" else LOG_FOLDER / instance


def log_shown(instance: Instance) -> str:
    """Give where an instance's log is, as you would type it: `~/` then the path."""
    return f"~/{log_folder(instance) / LOG_FILE}"


def log_to_file(folder: Path, redaction: Redaction) -> str | None:
    """Send every log line to the service's file in `folder`, or say why it cannot.

    The folder is made with mode 0700 and the file with 0600, and the file
    is rotated at 5 MB with three old ones kept. It takes the place of every
    handler the root logger had before. Each line is formatted,
    traceback and all, and then scrubbed of the secrets of `redaction`. An
    exception that reaches the top of the process is logged the same way.
    """
    path = folder / LOG_FILE
    try:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        # Made private before the handler opens it, and kept so: a file left
        # from before may have been made with another mode.
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600))
        os.chmod(path, 0o600)
        handler = RotatingFileHandler(
            path, maxBytes=MOST_BYTES, backupCount=OLD_FILES, encoding="utf-8"
        )
    except OSError as error:
        return f"The service's log {path} could not be opened: {error.strerror}."
    handler.setFormatter(
        ScrubbingFormatter(logging.Formatter(_FORMAT), redaction, "log")
    )
    root = logging.getLogger()
    # In place of the handler on standard error: under launchd that file is
    # never rotated, so it keeps only what Python writes as it dies.
    for earlier in root.handlers[:]:
        root.removeHandler(earlier)
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    for noisy in _QUIET:
        logging.getLogger(noisy).setLevel(logging.WARNING)
    sys.excepthook = _logged
    # A line that cannot be written, as on a full drive, is dropped. Python
    # would otherwise print its raw message and arguments, unscrubbed, to
    # standard error.
    logging.raiseExceptions = False
    return None


def _logged(
    kind: type[BaseException], error: BaseException, trace: TracebackType | None
) -> None:
    # Through the handlers, so the traceback is scrubbed as every line is.
    _log.critical("The service ended on an error.", exc_info=(kind, error, trace))
