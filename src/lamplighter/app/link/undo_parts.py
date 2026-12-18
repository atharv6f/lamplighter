"""The undo's parts: what works a plan out and carries it out, and the plans shown."""

from collections.abc import Callable
from dataclasses import dataclass

from lamplighter.app.link.shown_plans import ShownPlans
from lamplighter.core import UndoDeps


@dataclass(frozen=True)
class UndoParts:
    """What `undo.plan` and `undo.apply` work with.

    `service` gives the running service's own undo parts, which also make
    up for a connector change. It gives None in the reader, in safe mode,
    before the service has made its workers, and in a service whose tools
    cannot put files back. `own` is built from the store and the work
    folder, for a plan where the service gives none, and is None when the
    work folder cannot be opened. Both read the same store and the same
    folder, so a plan worked out with one is the plan the other works out.
    `shown` holds the plans shown lately.
    """

    service: Callable[[], UndoDeps | None]
    own: UndoDeps | None
    shown: ShownPlans

    def planner(self) -> UndoDeps | None:
        """Give the parts a plan is worked out with: the service's, else the own."""
        made = self.service()
        return self.own if made is None else made
