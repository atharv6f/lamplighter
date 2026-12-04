"""The `service` commands: install the launchd agents, start, stop and mend them."""

import os
import plistlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from lamplighter.adapters.drive import replace_flushed
from lamplighter.app.config import Config
from lamplighter.app.heartbeat_file import last_alive
from lamplighter.app.launchd import (
    AGENTS,
    EXIT_TIMEOUT_S,
    LAUNCHCTL_S,
    Ran,
    Runner,
    agent_plist,
    bootout_line,
    bootstrap_line,
    kickstart_line,
    model_program,
    out_log,
    phoenix_program,
    plist_path,
    print_line,
    service_program,
    start_line,
    state_in,
)
from lamplighter.app.safe_mode import clear_starts
from lamplighter.app.service_log import LOG_FOLDER

OUTSIDE = (
    "The service must run from a folder outside Documents, Desktop and"
    " Downloads, such as ~/lamplighter-service."
)
NOT_LOADED = (
    "The service is not loaded, so there was nothing to restart."
    " lamplighter service start starts it."
)
# A launchd agent that runs code from these fails with no prompt.
_PROTECTED = ("Documents", "Desktop", "Downloads")
# `bootout` can return before the agent has stopped, and a `bootstrap`
# straight after then fails, so the gone agent is waited for.
GONE_WAIT_S = 10.0
_GONE_POLL_S = 0.5
# launchd may hold a bootout, or a kickstart that kills, until the agent
# has exited, which for the service is its polite stop, so either may take
# the agent's whole exit time.
BOOTOUT_S = EXIT_TIMEOUT_S + 5.0
# A pull and a sync may fetch from the network, so they get longer.
GIT_S = 120.0
SYNC_S = 600.0


@dataclass(frozen=True, slots=True)
class Mac:
    """What the commands act on, and how they run programs and say what happened.

    `clone` is the folder the running code comes from, which the agents
    run. `pause` waits that many seconds.
    """

    home: Path
    clone: Path
    uid: int
    run: Runner
    pause: Callable[[float], None]
    out: TextIO
    err: TextIO


@dataclass(frozen=True, slots=True)
class LocalModel:
    """The local model's agent: its settings file, its entry and its weights."""

    settings: Path
    name: str
    weights: Path


def local_model(
    config: Config, settings: Path, name: str, weights: Path
) -> LocalModel | str:
    """Give the model's agent for an entry that stays on this Mac, or why not."""
    entry = next((e for e in config.models if e.name == name), None)
    if entry is None:
        return f"The settings have no model entry named {name}."
    if entry.local is None or not entry.profile.stays_on_mac:
        return f"{name} does not stay on this Mac."
    if not weights.is_file():
        return f"The weights file {weights} was not found."
    return LocalModel(settings.resolve(), name, weights.resolve())


def install(mac: Mac, model: LocalModel | None) -> int:
    """Write the plists and start each agent; the model's only with `model`."""
    clone = mac.clone.resolve()
    if any(clone.is_relative_to((mac.home / n).resolve()) for n in _PROTECTED):
        mac.err.write(f"{OUTSIDE}\n")
        return 1
    programs = {"service": service_program(clone), "phoenix": phoenix_program(clone)}
    if model is not None:
        programs["model"] = model_program(
            clone, model.settings, model.name, model.weights
        )
    try:
        _make_log_files(mac.home, tuple(programs))
        (mac.home / "Library" / "LaunchAgents").mkdir(parents=True, exist_ok=True)
    except OSError as error:
        mac.err.write(f"The agents' folders could not be made: {error.strerror}.\n")
        return 1
    for agent, program in programs.items():
        # Written again over one already loaded, which is stopped first.
        if _is_loaded(mac, agent) and not _booted_out(mac, agent):
            return 1
        plist = agent_plist(agent, program, clone, mac.home)
        try:
            replace_flushed(plist_path(mac.home, agent), plistlib.dumps(plist))
        except OSError as error:
            mac.err.write(
                f"The plist of {agent} could not be written: {error.strerror}.\n"
            )
            return 1
        if not _ran(mac, bootstrap_line(mac.uid, plist_path(mac.home, agent))):
            return 1
    mac.out.write(f"Installed and started: {', '.join(programs)}.\n")
    mac.out.write("macOS may show a notice that background items were added.\n")
    return 0


def uninstall(mac: Mac) -> int:
    """Stop each agent, wait until launchd has let it go, and delete its plist."""
    installed = _installed(mac)
    for agent in installed:
        if _is_loaded(mac, agent) and not _booted_out(mac, agent):
            return 1
        try:
            plist_path(mac.home, agent).unlink()
        except OSError as error:
            mac.err.write(
                f"The plist of {agent} could not be deleted: {error.strerror}.\n"
            )
            return 1
    mac.out.write(_listed("Uninstalled", installed, "No agent was installed."))
    return 0


def stop(mac: Mac, agent: str | None) -> int:
    """Stop one agent, or every agent installed; the service stops politely."""
    agents = _chosen(mac, agent)
    if agents is None:
        return 1
    for each in agents:
        if not _is_loaded(mac, each):
            mac.out.write(f"{each} was not running.\n")
        elif not _booted_out(mac, each):
            return 1
        else:
            mac.out.write(f"Stopped {each}.\n")
    return 0


def start(mac: Mac, agent: str | None) -> int:
    """Start one agent, or every agent installed."""
    agents = _chosen(mac, agent)
    if agents is None:
        return 1
    for each in agents:
        state = _state(mac, each)
        if state == "running":
            mac.out.write(f"{each} was running already.\n")
            continue
        # Loaded but not running, as after an exit of 0 that launchd did
        # not ask for, it is started in place: a bootstrap would fail.
        line = (
            bootstrap_line(mac.uid, plist_path(mac.home, each))
            if state is None
            else start_line(mac.uid, each)
        )
        if not _ran(mac, line):
            return 1
        mac.out.write(f"Started {each}.\n")
    return 0


def restart(mac: Mac) -> int:
    """Kill the service and start it again at once."""
    # The kill is the service's polite stop, which launchd may wait for.
    line = kickstart_line(mac.uid, "service")
    ran = mac.run(line, None, BOOTOUT_S)
    if ran.status == 0:
        mac.out.write("The service was started again.\n")
        return 0
    # launchd answers a kill of an agent it does not hold with a bare status
    # number, so the plain reason is given instead.
    if not _is_loaded(mac, "service"):
        mac.err.write(f"{NOT_LOADED}\n")
        return 1
    _said_failed(mac, line, ran, BOOTOUT_S)
    return 1


def status(mac: Mac, store: Path, answered: str | None) -> int:
    """Show the status the service gave, or when it was last alive and each agent."""
    if answered is not None:
        mac.out.write(f"{answered}\n")
        return 0
    alive = last_alive(store)
    if alive is None:
        mac.out.write("The service is not running, and it has never been alive.\n")
    else:
        at = alive.strftime("%Y-%m-%d %H:%M UTC")
        mac.out.write(f"The service is not running. It was last alive at {at}.\n")
    installed = _installed(mac)
    for agent in AGENTS:
        mac.out.write(f"{agent}: {_agent_state(mac, agent, installed)}\n")
    return 0


def update(mac: Mac) -> int:
    """Pull the clone, sync its packages, and start the service again on them."""
    changes = mac.run(["git", "status", "--porcelain"], mac.clone, GIT_S)
    if changes.status != 0:
        _said_failed(mac, ["git", "status", "--porcelain"], changes, GIT_S)
        return 1
    if changes.output.strip():
        mac.err.write(
            f"The clone at {mac.clone} has changes of its own, so it was not updated.\n"
        )
        return 1
    for line, seconds in ((["git", "pull", "--ff-only"], GIT_S), (_SYNC, SYNC_S)):
        if not _ran(mac, line, mac.clone, seconds):
            return 1
    return restart(mac)


def resume(mac: Mac, store: Path) -> int:
    """Leave safe mode: empty the count of starts, then start the service again."""
    cleared = clear_starts(store)
    if cleared is not None:
        mac.err.write(f"{cleared.message}\n")
        return 1
    mac.out.write("The count of starts is empty.\n")
    return restart(mac)


_SYNC = ["uv", "sync", "--frozen"]


def _make_log_files(home: Path, agents: Sequence[str]) -> None:
    # Made before a plist is loaded: launchd puts an agent whose log
    # cannot be opened in its penalty box. Each is yours only.
    folder = home / LOG_FOLDER
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    for agent in agents:
        path = out_log(home, agent)
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600))
        os.chmod(path, 0o600)


def _installed(mac: Mac) -> tuple[str, ...]:
    return tuple(a for a in AGENTS if plist_path(mac.home, a).exists())


def _chosen(mac: Mac, agent: str | None) -> tuple[str, ...] | None:
    installed = _installed(mac)
    if agent is None:
        return installed
    if agent not in installed:
        mac.err.write(f"{agent} is not installed: lamplighter service install.\n")
        return None
    return (agent,)


def _is_loaded(mac: Mac, agent: str) -> bool:
    return mac.run(print_line(mac.uid, agent), None, LAUNCHCTL_S).status == 0


def _state(mac: Mac, agent: str) -> str | None:
    # The agent's state, such as `running`, or None when it is not loaded.
    printed = mac.run(print_line(mac.uid, agent), None, LAUNCHCTL_S)
    return None if printed.status != 0 else state_in(printed.output)


def _booted_out(mac: Mac, agent: str) -> bool:
    if not _ran(mac, bootout_line(mac.uid, agent), seconds=BOOTOUT_S):
        return False
    for _ in range(int(GONE_WAIT_S / _GONE_POLL_S)):
        if not _is_loaded(mac, agent):
            return True
        mac.pause(_GONE_POLL_S)
    if not _is_loaded(mac, agent):
        return True
    mac.err.write(
        f"launchd still had {agent} {GONE_WAIT_S:.0f} seconds after it was"
        " stopped, so nothing more was done.\n"
    )
    return False


def _agent_state(mac: Mac, agent: str, installed: Sequence[str]) -> str:
    if agent not in installed:
        return "not installed"
    state = _state(mac, agent)
    return "not loaded" if state is None else state


def _ran(
    mac: Mac,
    line: Sequence[str],
    folder: Path | None = None,
    seconds: float = LAUNCHCTL_S,
) -> bool:
    ran = mac.run(line, folder, seconds)
    if ran.status == 0:
        return True
    _said_failed(mac, line, ran, seconds)
    return False


def _said_failed(mac: Mac, line: Sequence[str], ran: Ran, seconds: float) -> None:
    shown = " ".join(line)
    if ran.status is None:
        mac.err.write(f"{shown} did not end within {seconds:.0f} seconds.\n")
        return
    mac.err.write(f"{shown} failed with status {ran.status}.\n")
    if ran.output.strip():
        mac.err.write(f"{ran.output.rstrip()}\n")


def _listed(done: str, agents: Sequence[str], none: str) -> str:
    return f"{done}: {', '.join(agents)}.\n" if agents else f"{none}\n"
