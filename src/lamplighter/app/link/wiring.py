"""The wire of every capability that has parts of its own, one line each.

A capability adds its line here, and its wire in its own
`wire_<capability>.py`. Only `app/main.py` reads this list, and hands it
to the service and the reader, which run every wire when they build the
link: a wire may then use the service's own types without a loop in the
imports.
"""

from lamplighter.app.link.own_parts import Wire
from lamplighter.app.link.wire_connectors import wire_connectors
from lamplighter.app.link.wire_improvement import wire_improvement
from lamplighter.app.link.wire_repos import wire_repos
from lamplighter.app.link.wire_sites import wire_sites

WIRES: tuple[Wire, ...] = (
    wire_connectors,
    wire_improvement,
    wire_repos,
    wire_sites,
)
