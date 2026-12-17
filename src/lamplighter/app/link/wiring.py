"""The wire of every capability that has parts of its own, one line each.

A capability adds its line here, and its wire in its own
`wire_<capability>.py`. Only `app/main.py` reads this list, and hands it
to the service and the reader, which run every wire when they build the
link: a wire may then use the service's own types without a loop in the
imports.
"""

from lamplighter.app.link.own_parts import Wire
from lamplighter.app.link.wire_audit import wire_audit, wire_label_giving
from lamplighter.app.link.wire_checks import wire_check_trying, wire_checks
from lamplighter.app.link.wire_job_drafting import wire_job_drafting
from lamplighter.app.link.wire_job_rehearsing import wire_job_rehearsing
from lamplighter.app.link.wire_jobs import wire_jobs
from lamplighter.app.link.wire_repos import wire_repos

WIRES: tuple[Wire, ...] = (
    wire_audit,
    wire_label_giving,
    wire_checks,
    wire_check_trying,
    wire_jobs,
    wire_job_drafting,
    wire_job_rehearsing,
    wire_repos,
)
