"""The faults of a plan that one call meets: a store down, a lie, a break, a check.

A store's failure, the network down and the local model down each last
a while and meet every call they cover. Each of the others is used up
by the first call it hits, at or after its time, so a call asked again
after a kill gets its true answer, as a fault of the world that has
passed. What is used up outlives every process, as the world does.
"""

from collections.abc import Callable, Sequence
from typing import Literal

from tests.faults.plan import Fault, FaultKind

type CheckFault = Literal["crash", "timeout"]
type NetworkDown = Literal["refused", "silent"]


class CallFaults:
    """The faults of one run's plan that a call meets.

    Every time is in true seconds from the stretch's start, which the
    simulated Mac's monotonic clock counts, sleeps of the machine too.
    """

    def __init__(self, faults: Sequence[Fault]) -> None:
        """Hold the plan's faults. Those of other kinds are never met here."""
        self._faults = tuple(faults)
        self._used: set[int] = set()

    def store_down(self, call: str, now_s: float) -> bool:
        """Say whether `call`, such as `outbox.due`, is to a store down at `now_s`."""
        return any(
            call.startswith(f"{fault.target}.")
            for fault in self._covering("failure", now_s)
        )

    def network_down(self, now_s: float) -> NetworkDown | None:
        """Say how the Mac's network is down at `now_s`, or None when it is up."""
        for fault in self._covering("offline", now_s):
            assert fault.target in ("refused", "silent"), fault
            return fault.target
        return None

    def local_model_down(self, now_s: float) -> bool:
        """Say whether the model on the Mac is down at `now_s`."""
        return bool(self._covering("model_down", now_s))

    def lies(self, call_id: str, now_s: float) -> bool:
        """Say whether the play of the stretch's call `call_id` at `now_s` lies."""
        return (
            self._hit("lie", now_s, lambda fault: fault.target == call_id) is not None
        )

    def breaks_after(self, tag: str, step: int, now_s: float) -> float | None:
        """Give the share of its pieces a reply plays before it breaks, or None.

        The reply is the step `step` of the turn tagged `tag`, played at `now_s`.
        """
        reply = f"{tag}#{step}"
        hit = self._hit("break", now_s, lambda fault: fault.target == reply)
        return None if hit is None else hit.size

    def check_fails(self, job_id: str, attempt: int, due_s: float) -> CheckFault | None:
        """Say how the check of a job's run due at `due_s` fails, or None.

        `attempt` is 0 for the job's own run, and one more for each repair.
        """
        hit = self._hit(
            "check",
            due_s,
            lambda fault: (
                str(fault.target).startswith(f"{job_id}/") and fault.size == attempt
            ),
        )
        if hit is None:
            return None
        how = str(hit.target).rpartition("/")[2]
        assert how in ("crash", "timeout"), hit
        return how

    def _covering(self, kind: FaultKind, now_s: float) -> list[Fault]:
        # The faults of `kind` that last a while and cover `now_s`.
        covering: list[Fault] = []
        for fault in self._faults:
            if fault.kind != kind:
                continue
            assert fault.size is not None, fault
            if fault.at <= now_s < fault.at + fault.size:
                covering.append(fault)
        return covering

    def _hit(
        self, kind: FaultKind, at_s: float, fits: Callable[[Fault], bool]
    ) -> Fault | None:
        # The first fault of `kind` not used yet, due by `at_s`, that fits
        # the call, which it is then used up by.
        for place, fault in enumerate(self._faults):
            due = fault.kind == kind and fault.at <= at_s
            if place not in self._used and due and fits(fault):
                self._used.add(place)
                return fault
        return None
