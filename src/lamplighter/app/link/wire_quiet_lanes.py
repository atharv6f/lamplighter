"""The quiet lanes' wire: the running service's lanes, or none in the reader."""

from functools import partial

from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.link.quiet_lanes import QuietLanes
from lamplighter.app.worker_lanes import working_sessions


def wire_quiet_lanes(sources: WireSources) -> QuietLanes:
    """Give the lanes work waits on, as the running service has them."""
    service = sources.service
    if service is None:
        # The reader runs no turn, so work there runs at once.
        return QuietLanes(workers=lambda: None, working=tuple, clock=sources.clock)
    return QuietLanes(
        workers=service.workers,
        working=partial(working_sessions, service.readies),
        clock=sources.clock,
    )
