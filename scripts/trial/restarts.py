"""Each kill or kickstart of the trial, the start that followed it, and launchd's rule.

launchd starts a job at most once every 10 seconds by default
(launchd.plist(5), `ThrottleInterval`), and the service has been up far
longer before each kill, so the next start may come at once. A start must
be at least 10 seconds after the start before it, and at most 30 seconds
after the kill, which leaves room for Python's start. A kickstart first
stops the service politely, and launchd waits for that up to the agent's
exit time of 30 seconds, so its start may come that much later.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from lamplighter.app.launchd import EXIT_TIMEOUT_S

FROM_LAST_START = timedelta(seconds=10)
FROM_KILL = timedelta(seconds=30)
POLITE_STOP = timedelta(seconds=EXIT_TIMEOUT_S)


@dataclass(frozen=True, slots=True)
class Restart:
    """One kill or kickstart, and what launchd and the store said after it.

    `kind` is "kill" or "kickstart". `run_open` says whether a run was open
    as a kill landed, and is None for a kickstart. `runs_before` and
    `runs_after` are `launchctl print`'s `runs`, and `started_at` is the
    time on the line of `<store>/starts` with the new pid. A None is a
    value that was never read.
    """

    kind: str
    at: datetime
    run_open: bool | None
    old_pid: int | None
    new_pid: int | None
    runs_before: int | None
    runs_after: int | None
    started_at: datetime | None


def restart_wrong(restart: Restart, last_start: datetime | None) -> list[str]:
    """Give each way the start after `restart` broke the rule, after `last_start`."""
    name = f"the {restart.kind} at {restart.at:%H:%M:%S}"
    if restart.old_pid is None:
        return [f"no running process took {name}"]
    if restart.new_pid is None:
        return [f"no new process followed {name}"]
    wrong: list[str] = []
    if restart.runs_before is None or restart.runs_after != restart.runs_before + 1:
        wrong.append(
            f"launchd's runs went from {restart.runs_before} to {restart.runs_after}"
            f" over {name}"
        )
    if restart.started_at is None:
        return [*wrong, f"the start after {name} is not the last line of starts"]
    bound = FROM_KILL + (POLITE_STOP if restart.kind == "kickstart" else timedelta())
    if restart.started_at - restart.at > bound:
        wrong.append(
            f"the start after {name} came more than {bound.seconds} seconds later"
        )
    if last_start is not None and restart.started_at - last_start < FROM_LAST_START:
        wrong.append(f"the start after {name} came within 10 seconds of the one before")
    return wrong


def start_after(restart: Restart, last_start: datetime | None) -> datetime | None:
    """Give the start the next restart is judged from.

    It is this restart's own, or `last_start` when this one's was never read.
    """
    return restart.started_at or last_start
