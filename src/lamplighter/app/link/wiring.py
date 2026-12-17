"""The wire of every capability that has parts of its own, one line each.

A capability adds its line here, and its wire in its own
`wire_<capability>.py`. Only `app/main.py` reads this list, and hands it
to the service and the reader, which run every wire when they build the
link: a wire may then use the service's own types without a loop in the
imports.
"""

from lamplighter.app.link.own_parts import Wire
from lamplighter.app.link.wire_coding import wire_coding
from lamplighter.app.link.wire_folders import wire_folders
from lamplighter.app.link.wire_jobs import wire_jobs
from lamplighter.app.link.wire_quiet_lanes import wire_quiet_lanes
from lamplighter.app.link.wire_repos import wire_repos
from lamplighter.app.link.wire_run_record import wire_idle_folds, wire_run_record
from lamplighter.app.link.wire_sessions import wire_session_shelf, wire_sessions
from lamplighter.app.link.wire_undo import wire_undo

WIRES: tuple[Wire, ...] = (
    wire_sessions,
    wire_session_shelf,
    wire_folders,
    wire_run_record,
    wire_idle_folds,
    wire_quiet_lanes,
    wire_undo,
    wire_coding,
    wire_repos,
    wire_jobs,
)
