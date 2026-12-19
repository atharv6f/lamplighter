"""The programs launchd runs for one instance, as `launchctl print` finds them now."""

from dataclasses import dataclass
from pathlib import Path

from lamplighter.app.config import Instance
from lamplighter.app.launchd import (
    LAUNCHCTL_S,
    Runner,
    agents_of,
    label,
    plist_path,
    print_line,
    state_in,
    unit,
)
from lamplighter.ports import owner_records as records

# What each agent is, in the words the app shows. The two screens are
# both the detector: the one in use and the candidate beside it.
_WHAT = {
    "service": "service",
    "model": "model",
    "phoenix": "trace_viewer",
    "screen": "detector",
    "screen-candidate": "detector",
}


@dataclass(frozen=True)
class LaunchAgents:
    """Where an instance's agents are written, and how launchd is asked about them.

    `home` holds the plists, `uid` is the launchd domain's, and `run` runs
    `launchctl`. `app/main.py` builds this for the service and the reader.
    """

    home: Path
    uid: int
    instance: Instance
    run: Runner


def agents_now(agents: LaunchAgents) -> tuple[records.Agent, ...]:
    """Give each agent whose plist is written, and whether launchd runs it now.

    An agent runs when `launchctl print` finds it and says `running`. An
    agent that launchd does not know, or that has stopped, does not. It
    runs one `launchctl` a agent, each with its own time limit, so it can
    take seconds: call it off the event loop.
    """
    found: list[records.Agent] = []
    for agent in agents_of(agents.instance):
        name = unit(agents.instance, agent)
        if not plist_path(agents.home, name).is_file():
            continue
        printed = agents.run(print_line(agents.uid, name), None, LAUNCHCTL_S)
        running = printed.status == 0 and state_in(printed.output) == "running"
        found.append(
            records.Agent(label=label(name), what=_WHAT[agent], running=running)
        )
    return tuple(found)
