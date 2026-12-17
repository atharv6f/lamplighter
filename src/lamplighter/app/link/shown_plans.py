"""The undo plans the service has shown, so a yes names one by its hash alone."""

from lamplighter.core import UndoPlan, plan_hash
from lamplighter.ports import Clock

# How many shown plans are kept, and for how long. A yes to a plan no
# longer kept is refused as changed since shown, and the client reads the
# plan again: the safe direction, and what a restart gives too.
SHOWN_PLANS_KEPT = 16
SHOWN_PLAN_S = 600.0


class ShownPlans:
    """The plans shown lately, by hash, each with the scope it was asked for.

    They are kept in memory only, at most `SHOWN_PLANS_KEPT`, each for
    `SHOWN_PLAN_S` seconds, the oldest dropped first.
    """

    def __init__(self, clock: Clock) -> None:
        """Start with no plan kept."""
        self._clock = clock
        # Each plan by its hash, with the clock's seconds when it was shown,
        # oldest first.
        self._plans: dict[str, tuple[float, UndoPlan]] = {}

    def keep(self, plan: UndoPlan) -> str:
        """Keep a plan as shown now, and give its hash."""
        self._drop_old()
        shown = plan_hash(plan)
        # Shown again, it is kept as the newest.
        self._plans.pop(shown, None)
        self._plans[shown] = (self._clock.monotonic(), plan)
        while len(self._plans) > SHOWN_PLANS_KEPT:
            del self._plans[next(iter(self._plans))]
        return shown

    def find(self, session_id: str, shown: str) -> UndoPlan | None:
        """Give the plan of that hash shown for that session, or None."""
        self._drop_old()
        kept = self._plans.get(shown)
        if kept is None or kept[1].session_id != session_id:
            return None
        return kept[1]

    def _drop_old(self) -> None:
        now = self._clock.monotonic()
        for shown, (at, _) in list(self._plans.items()):
            if now - at > SHOWN_PLAN_S:
                del self._plans[shown]
