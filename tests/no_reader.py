"""A config's reader for tests: none, or the same one for every config."""

from collections.abc import Callable

from lamplighter.app.child_tools import OpenChild
from lamplighter.app.config import Config


def no_reader(config: Config) -> OpenChild | None:
    """Give no reader, whatever the config's browser."""
    del config
    return None


def only_reader(reader: OpenChild | None) -> Callable[[Config], OpenChild | None]:
    """Give the builder that gives `reader` for every config."""
    return lambda config: reader
