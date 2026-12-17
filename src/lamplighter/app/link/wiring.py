"""The wire of every capability that has parts of its own, one line each.

A capability adds its line here, and its wire in its own
`wire_<capability>.py`. Only `app/main.py` reads this list, and hands it
to the service and the reader, which run every wire when they build the
link: a wire may then use the service's own types without a loop in the
imports.
"""

from lamplighter.app.link.own_parts import Wire
from lamplighter.app.link.wire_bench import wire_bench
from lamplighter.app.link.wire_compare import wire_compare
from lamplighter.app.link.wire_models import wire_models
from lamplighter.app.link.wire_privacy import wire_privacy
from lamplighter.app.link.wire_usage import wire_usage
from lamplighter.app.link.wire_version import wire_version

WIRES: tuple[Wire, ...] = (
    wire_version,
    wire_models,
    wire_usage,
    wire_privacy,
    wire_bench,
    wire_compare,
)
