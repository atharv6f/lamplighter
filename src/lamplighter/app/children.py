"""Builds each sub-run child's tools in a chat or the service, by the child's kind."""

from lamplighter.app.child_tools import OpenChild, by_kind
from lamplighter.app.read_child import read_only_child
from lamplighter.core import EXPLORE, READ_PAGES
from lamplighter.ports import ToolProvider


def session_children(tools: ToolProvider, reader: OpenChild | None) -> OpenChild:
    """Give the builder of each child's tools for a session with these tools.

    An explorer reads with the session's own tools. A reader gets a
    browser from `reader`, which `main.py` builds, and is None when the
    settings have no browser, so a reader's start then fails.
    """
    builders = {EXPLORE: read_only_child(tools)}
    if reader is not None:
        builders[READ_PAGES] = reader
    return by_kind(builders)
