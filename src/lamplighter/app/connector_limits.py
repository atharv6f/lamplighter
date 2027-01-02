"""The limits each of your mapping files is read under, from the settings."""

import sys

from lamplighter.app.code_place import CODE
from lamplighter.app.config import Config
from lamplighter.app.connector_file import FileLimits


def connector_limits(config: Config) -> FileLimits:
    """Give the limits: your cap on an answer, and the one server with no sign-in."""
    return FileLimits(
        config.tools.output_cap_chars,
        sys.executable,
        str(CODE.files / "bench" / "connectors" / "fake_server.py"),
    )
