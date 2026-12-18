"""The wire of every capability that has parts of its own, one line each.

A capability adds its line here, and its wire in its own
`wire_<capability>.py`. Only `app/main.py` reads this list, and hands it
to the service and the reader, which run every wire when they build the
link: a wire may then use the service's own types without a loop in the
imports.
"""

from lamplighter.app.link.own_parts import Wire
from lamplighter.app.link.wire_folders import wire_folders
from lamplighter.app.link.wire_manage_sessions import wire_manage_sessions
from lamplighter.app.link.wire_reply_place import wire_reply_place
from lamplighter.app.link.wire_safe_mode_messages import wire_safe_mode_messages
from lamplighter.app.link.wire_search import wire_search

WIRES: tuple[Wire, ...] = (
    wire_folders,
    wire_manage_sessions,
    wire_reply_place,
    wire_safe_mode_messages,
    wire_search,
)
