"""The service's own log file: private, rotated, and with no secret in any line.

Each test changes the root logger; the shared fixture in `conftest.py` puts
it back.
"""

import logging
import stat
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

import pytest

from lamplighter.adapters.redacting import Redaction
from lamplighter.app.service_log import LOG_FILE, MOST_BYTES, OLD_FILES, log_to_file
from tests.redaction_kit import MADE_UP_KEY, made_up_key
from tests.test_redaction import Hits

PLACEHOLDER = "<secret anthropic>"


def scrub() -> tuple[Redaction, Hits]:
    hits = Hits()
    return Redaction((made_up_key(),), hits), hits


def flushed() -> None:
    for handler in logging.getLogger().handlers:
        handler.flush()


def mode_of(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_the_folder_and_the_file_are_private_even_when_left_open_before(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "Logs" / "Lamplighter"
    folder.mkdir(parents=True)
    (folder / LOG_FILE).write_text("A line from before.\n")
    (folder / LOG_FILE).chmod(0o644)
    redaction, _ = scrub()
    assert log_to_file(folder, redaction) is None
    assert mode_of(folder / LOG_FILE) == 0o600
    # A folder made by the call itself.
    other = tmp_path / "Other" / "Lamplighter"
    assert log_to_file(other, redaction) is None
    assert mode_of(other) == 0o700
    assert mode_of(other / LOG_FILE) == 0o600
    # The line from before is kept: the file is added to.
    assert (folder / LOG_FILE).read_text().startswith("A line from before.\n")


def test_the_file_takes_the_place_of_every_handler_and_is_rotated(
    tmp_path: Path,
) -> None:
    logging.getLogger().addHandler(logging.StreamHandler())
    redaction, _ = scrub()
    assert log_to_file(tmp_path, redaction) is None
    [handler] = logging.getLogger().handlers
    assert isinstance(handler, RotatingFileHandler)
    assert Path(handler.baseFilename) == tmp_path / LOG_FILE
    assert (handler.maxBytes, handler.backupCount) == (MOST_BYTES, OLD_FILES)
    assert (MOST_BYTES, OLD_FILES) == (5 * 1024 * 1024, 3)


def test_a_line_and_its_traceback_are_written_with_no_secret(tmp_path: Path) -> None:
    redaction, hits = scrub()
    assert log_to_file(tmp_path, redaction) is None
    child = logging.getLogger("lamplighter.made_up")
    child.info("Made-up line with %s in it.", MADE_UP_KEY)
    try:
        raise ValueError(f"made-up error about {MADE_UP_KEY}")
    except ValueError:
        child.exception("Made-up failure.")
    flushed()
    text = (tmp_path / LOG_FILE).read_text()
    assert MADE_UP_KEY not in text
    assert f"INFO lamplighter.made_up: Made-up line with {PLACEHOLDER} in it." in text
    assert f"ValueError: made-up error about {PLACEHOLDER}" in text
    # Each hit is told; the handler may format a record twice, once to
    # measure it for the rotation.
    assert hits.calls and set(hits.calls) == {("log", "anthropic")}


def test_the_request_loggers_say_only_warnings(tmp_path: Path) -> None:
    redaction, _ = scrub()
    assert log_to_file(tmp_path, redaction) is None
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).info("Made-up request line.")
        logging.getLogger(name).warning("Made-up %s warning.", name)
    flushed()
    text = (tmp_path / LOG_FILE).read_text()
    assert "Made-up request line." not in text
    assert "Made-up httpx warning." in text
    assert "Made-up httpcore warning." in text


def test_an_error_that_ends_the_process_is_logged_with_no_secret(
    tmp_path: Path,
) -> None:
    redaction, _ = scrub()
    assert log_to_file(tmp_path, redaction) is None
    try:
        raise RuntimeError(f"made-up end with {MADE_UP_KEY}")
    except RuntimeError as error:
        sys.excepthook(RuntimeError, error, error.__traceback__)
    flushed()
    text = (tmp_path / LOG_FILE).read_text()
    assert "CRITICAL" in text and "The service ended on an error." in text
    assert f"RuntimeError: made-up end with {PLACEHOLDER}" in text
    assert MADE_UP_KEY not in text


def test_a_folder_that_cannot_be_made_is_said_and_nothing_changes(
    tmp_path: Path,
) -> None:
    (tmp_path / "Logs").write_text("A file where the folder would go.\n")
    before = logging.getLogger().handlers[:]
    redaction, _ = scrub()
    said = log_to_file(tmp_path / "Logs" / "Lamplighter", redaction)
    assert said is not None
    assert said.startswith(f"The service's log {tmp_path}/Logs/Lamplighter/")
    assert said.endswith("could not be opened: Not a directory.")
    assert logging.getLogger().handlers == before


def test_a_line_that_cannot_be_written_prints_nothing_unscrubbed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    redaction, _ = scrub()
    assert log_to_file(tmp_path, redaction) is None
    [handler] = logging.getLogger().handlers
    assert isinstance(handler, RotatingFileHandler)
    # As a full drive would: the write fails.
    assert handler.stream is not None
    handler.stream.close()
    logging.getLogger("lamplighter.made_up").warning("Made-up %s.", MADE_UP_KEY)
    assert MADE_UP_KEY not in capsys.readouterr().err
    # Its file is closed already, so the fixture must not flush it.
    logging.getLogger().removeHandler(handler)
