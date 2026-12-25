"""The `service` commands: install the launchd agents, start, stop and mend them."""

import os
import plistlib
import tomllib
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TextIO, cast

from lamplighter.adapters.drive import replace_flushed
from lamplighter.adapters.owner_socket_server import MAX_PATH_BYTES, SOCKET_FILE
from lamplighter.app.config import Config, Instance, command_of, store_folder
from lamplighter.app.heartbeat_file import last_alive
from lamplighter.app.launchd import (
    CANNOT_RUN,
    EXIT_TIMEOUT_S,
    LAUNCHCTL_S,
    Ran,
    Runner,
    agent_plist,
    agents_named,
    agents_of,
    bootout_line,
    bootstrap_line,
    kickstart_line,
    model_program,
    out_log,
    phoenix_program,
    plist_path,
    print_line,
    screen_program,
    service_program,
    start_line,
    state_in,
    trial_program,
    unit,
)
from lamplighter.app.safe_mode import clear_starts
from lamplighter.app.service_log import log_folder
from lamplighter.ports import utc_text
from lamplighter.ports.json_value import JsonObject

OUTSIDE = (
    "The service must run from a folder outside Documents, Desktop and"
    " Downloads, such as ~/lamplighter-service."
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
# A check of the settings starts Python on the new code, slow the first time.
CHECK_S = 120.0


@dataclass(frozen=True, slots=True)
class Mac:
    """What the commands act on, and how they run programs and say what happened.

    `clone` is the folder the running code comes from, which the agents
    run. `pause` waits that many seconds. `instance` is the one the
    settings file names: the commands act on its agents only. `failures`
    gets each failure a command met, as its reason, one of `REASONS`, and
    the words it writes to `err`.
    """

    home: Path
    clone: Path
    uid: int
    run: Runner
    pause: Callable[[float], None]
    out: TextIO
    err: TextIO
    instance: Instance = "main"
    failures: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])


# Why a command failed, as its JSON form names it for the app.
REASONS = (
    # The clone or the settings are in a folder macOS guards from launchd.
    "protected_folder",
    # The trial's settings or store do not fit, as `trial_refusal` says.
    "bad_trial_settings",
    # A folder, a plist or a file could not be read, written or deleted.
    "write_failed",
    # launchctl, git or uv ended with a failure, or did not end in time.
    "program_failed",
    # launchd still held an agent after it was stopped.
    "still_loaded",
    # launchd does not hold the service, so there is nothing to restart.
    "not_loaded",
    # The agent named is not installed.
    "not_installed",
    # The agent or the step is your instance's, and these are the trial's.
    "not_this_instance",
    # The clone has changes of its own besides your settings, so it was not updated.
    "clone_changed",
    # Your settings and the new version change the same lines, so nothing moved.
    "settings_clash",
    # The updated code does not load your settings, so the service was not restarted.
    "settings_do_not_load",
    # Your service's plist could not be read, or names no folder it starts in.
    "plist_unreadable",
    # The command's arguments do not fit together.
    "bad_request",
)


@dataclass(frozen=True, slots=True)
class LocalModel:
    """The local model's agent: its settings file, its entry and its weights."""

    settings: Path
    name: str
    weights: Path


def not_loaded(instance: Instance) -> str:
    """Give the refusal of a restart when launchd does not hold the service."""
    return (
        "The service is not loaded, so there was nothing to restart."
        f" {command_of(instance)} service start starts it."
    )


NOT_LOADED = not_loaded("main")


def local_model(
    config: Config, settings: Path, name: str, weights: Path
) -> LocalModel | str:
    """Give the model's agent for an entry that stays on this Mac, or why not."""
    entry = next((e for e in config.models if e.name == name), None)
    if entry is None:
        return f"The settings have no model entry named {name}."
    if entry.yours is not None:
        return f"{name} is run by an app of yours, or from a file when it is used."
    if entry.local is None or not entry.profile.stays_on_mac:
        return f"{name} does not stay on this Mac."
    # Weights split over several files are given as their folder.
    if not weights.is_file() and not weights.is_dir():
        return f"The weights {weights} were not found."
    return LocalModel(settings.resolve(), name, weights.resolve())


def install(mac: Mac, model: LocalModel | None) -> int:
    """Write your plists and start each agent; the model's only with `model`.

    The screen's two agents are always written: one whose config serves no
    screen ends at once, and stays down until the service starts it again.
    """
    clone = mac.clone.resolve()
    if _protected(mac.home, clone):
        return refused(mac, "protected_folder", OUTSIDE)
    programs = {"service": service_program(clone), "phoenix": phoenix_program(clone)}
    if model is not None:
        programs["model"] = model_program(
            clone, model.settings, model.name, model.weights
        )
    programs["screen"] = screen_program(clone, "active")
    programs["screen-candidate"] = screen_program(clone, "candidate")
    return _installed_agents(mac, programs)


def install_trial(mac: Mac, settings: Path, store: Path) -> int:
    """Write the trial's service plist, on `settings` and `store`, and start it.

    Refused, with nothing written, for the reasons of `trial_refusal`.
    """
    clone = mac.clone.resolve()
    if _protected(mac.home, clone):
        return refused(mac, "protected_folder", OUTSIDE)
    refusal = trial_refusal(mac.home, settings, store, clone)
    if refusal is not None:
        return refused(mac, "bad_trial_settings", refusal)
    return _installed_agents(mac, {"service": trial_program(clone, settings)})


def trial_refusal(home: Path, settings: Path, store: Path, clone: Path) -> str | None:
    """Give why the trial may not be installed on these settings, or None.

    The settings must be named by an absolute path outside the folders
    macOS guards. The store's socket path must fit a Unix socket, and the
    store must not be your instance's: the one the `lamplighter.toml` of
    your installed service's clone names, or of `clone` when none is
    installed.
    """
    if not settings.is_absolute():
        return (
            "Name the trial's settings by an absolute path, such as"
            " --config ~/lamplighter-service/trial.toml."
        )
    if _protected(home, settings.resolve()):
        return (
            "The trial's settings must be outside Documents, Desktop and Downloads,"
            " which macOS guards from programs that launchd starts."
        )
    socket = store / SOCKET_FILE
    if len(os.fsencode(socket)) > MAX_PATH_BYTES:
        return (
            f"The trial's socket path {socket} is longer than {MAX_PATH_BYTES}"
            " bytes. Choose a store with a shorter path."
        )
    your_clone = installed_clone(home, clone)
    if isinstance(your_clone, str):
        return your_clone
    yours = main_store(home, your_clone / MAIN_SETTINGS)
    if isinstance(yours, str):
        return yours
    if yours is not None and yours.resolve() == store.resolve():
        return f"The trial's store {store} is your instance's store. Give it its own."
    return None


def installed_clone(home: Path, clone: Path) -> Path | str:
    """Give the clone your installed service runs from, `clone` with none, or why not.

    It is the folder its plist starts it in, where it reads its settings.
    """
    plist = plist_path(home, unit("main", "service"))
    try:
        with plist.open("rb") as file:
            values: object = plistlib.load(file)
    except FileNotFoundError:
        return clone
    except (OSError, plistlib.InvalidFileException):
        return f"Your service's plist {plist} could not be read."
    folder = (
        cast(dict[str, object], values).get("WorkingDirectory")
        if isinstance(values, dict)
        else None
    )
    if not isinstance(folder, str):
        return f"Your service's plist {plist} names no folder it starts in."
    return Path(folder)


def main_store(home: Path, settings: Path) -> Path | str | None:
    """Give the store your instance's settings name, None with no file, or why not.

    Only `[store] dir` is read, so a setting elsewhere in the file that is
    out of date does not stop the trial.
    """
    unread = (
        f"The store of your instance could not be read from {settings}, so"
        " the trial's store could not be checked against it."
    )
    try:
        with settings.open("rb") as file:
            plain = tomllib.load(file)
    except FileNotFoundError:
        return None
    except (OSError, tomllib.TOMLDecodeError):
        return unread
    table: object = plain.get("store")
    setting = (
        cast(dict[str, object], table).get("dir") if isinstance(table, dict) else None
    )
    if not isinstance(setting, str):
        return unread
    try:
        return store_folder(setting, home)
    except ValueError:
        return unread


def _installed_agents(mac: Mac, programs: dict[str, list[str]]) -> int:
    clone = mac.clone.resolve()
    try:
        _make_log_files(mac.home, mac.instance, tuple(programs))
        (mac.home / "Library" / "LaunchAgents").mkdir(parents=True, exist_ok=True)
    except OSError as error:
        why = f"The agents' folders could not be made: {error.strerror}."
        return refused(mac, "write_failed", why)
    for agent, program in programs.items():
        # Written again over one already loaded, which is stopped first.
        if _is_loaded(mac, agent) and not _booted_out(mac, agent):
            return 1
        plist = agent_plist(mac.instance, agent, program, clone, mac.home)
        try:
            replace_flushed(_plist(mac, agent), plistlib.dumps(plist))
        except OSError as error:
            why = f"The plist of {agent} could not be written: {error.strerror}."
            return refused(mac, "write_failed", why)
        if not _ran(mac, bootstrap_line(mac.uid, _plist(mac, agent))):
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
            _plist(mac, agent).unlink()
        except OSError as error:
            why = f"The plist of {agent} could not be deleted: {error.strerror}."
            return refused(mac, "write_failed", why)
    mac.out.write(_listed("Uninstalled", installed, "No agent was installed."))
    return 0


def stop(mac: Mac, name: str | None) -> int:
    """Stop the agents a name stands for, or every agent installed.

    The service stops politely.
    """
    agents = _chosen(mac, name)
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


def start(mac: Mac, name: str | None) -> int:
    """Start the agents a name stands for, or every agent installed."""
    agents = _chosen(mac, name)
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
            bootstrap_line(mac.uid, _plist(mac, each))
            if state is None
            else start_line(mac.uid, unit(mac.instance, each))
        )
        if not _ran(mac, line):
            return 1
        mac.out.write(f"Started {each}.\n")
    return 0


def restart(mac: Mac) -> int:
    """Kill the service and start it again at once."""
    # The kill is the service's polite stop, which launchd may wait for.
    line = kickstart_line(mac.uid, unit(mac.instance, "service"))
    ran = mac.run(line, None, BOOTOUT_S)
    if ran.status == 0:
        mac.out.write("The service was started again.\n")
        return 0
    # launchd answers a kill of an agent it does not hold with a bare status
    # number, so the plain reason is given instead.
    if not _is_loaded(mac, "service"):
        return refused(mac, "not_loaded", not_loaded(mac.instance))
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
    for agent in agents_of(mac.instance):
        mac.out.write(f"{agent}: {_agent_state(mac, agent, installed)}\n")
    return 0


def status_fields(mac: Mac, store: Path) -> JsonObject:
    """Give what the app reads when the service's socket does not open.

    `running` says launchd runs the service's process, so the service is
    starting, and `heartbeat_at` is the time it was last alive, or None.
    `socket` is the full path the service opens, `installed` says the
    service's agent is, and `weights_on_mac` says the local model's agent
    is installed and the weights it names are on this Mac. The trial runs
    your instance's model, so the model's agent is always yours.
    """
    alive = last_alive(store)
    return {
        "running": _state(mac, "service") == "running",
        "heartbeat_at": None if alive is None else utc_text(alive),
        "socket": str((store / SOCKET_FILE).absolute()),
        "installed": _plist(mac, "service").exists(),
        "weights_on_mac": _weights_on_mac(mac.home),
    }


def _weights_on_mac(home: Path) -> bool:
    # The model's agent names its weights last among its arguments.
    try:
        with plist_path(home, unit("main", "model")).open("rb") as file:
            values: object = plistlib.load(file)
    except (OSError, plistlib.InvalidFileException):
        return False
    program = (
        cast(dict[str, object], values).get("ProgramArguments")
        if isinstance(values, dict)
        else None
    )
    if not isinstance(program, list) or not program:
        return False
    weights = cast(list[object], program)[-1]
    return isinstance(weights, str) and Path(weights).exists()


@dataclass(frozen=True, slots=True)
class _Settings:
    # Your own file, as read and as copied to git's folder, and the joined one.
    yours: str
    copy: Path
    joined: str


def update(mac: Mac) -> int:
    """Pull the clone your service runs from, sync its packages, and restart it.

    The clone is the one the service's plist starts it in, which may not be
    the clone this command runs from: the app runs it from the clone it was
    built from. Only your instance updates: the trial shares your clone, so
    a pull for it would change the code your service runs too.

    Your settings file is tracked in the clone and holds your own lines, so
    an edit of it does not stop the update: its lines are joined with the
    new version's file, as `_pull_keeping_settings` does. Any other change
    in the clone stops the update before anything changes. The new code
    must sync its packages and load the settings before the restart; when
    it does not, the clone goes back to the commit the service runs, with
    your own file.
    """
    if mac.instance != "main":
        return refused(
            mac,
            "not_this_instance",
            "The trial shares your clone. Update it with your own settings,"
            " then restart the trial.",
        )
    clone = installed_clone(mac.home, mac.clone)
    if isinstance(clone, str):
        return refused(mac, "plist_unreadable", clone)
    changes = _changes_of_yours(mac, clone)
    if changes is None:
        return 1
    # The commit the service runs, to go back to if the new code fails.
    before = _answer(mac, clone, ["git", "rev-parse", "HEAD"])
    if before is None:
        return 1
    settings: _Settings | None = None
    if changes:
        settings = _pull_keeping_settings(mac, clone)
        pulled = settings is not None
    else:
        pulled = _ran(mac, ["git", "pull", "--ff-only"], clone, GIT_S)
    if not pulled:
        return 1
    # New code without its packages, or that cannot load your settings,
    # must not be in the clone when the service next starts.
    if not _ran(mac, _SYNC, clone, SYNC_S) or not _loads_settings(mac, clone):
        _go_back(mac, clone, before.strip(), settings)
        return 1
    mac.out.write(f"Updated the clone at {clone}.\n")
    return restart(mac)


def _changes_of_yours(mac: Mac, clone: Path) -> str | None:
    # The clone's changes, when your settings file is the only one changed.
    changes = _answer(mac, clone, ["git", "status", "--porcelain"])
    if changes is None:
        return None
    others = [entry[3:] for entry in changes.splitlines() if entry not in _EDITED]
    if others:
        refused(
            mac,
            "clone_changed",
            f"The clone at {clone} has changed files besides your settings, so it"
            f" was not updated: {', '.join(others)}. Commit them or put them aside,"
            " then update again.",
        )
        return None
    return changes


def _loads_settings(mac: Mac, clone: Path) -> bool:
    # The new code reads the settings before the service restarts on them,
    # since a service that cannot start is worse than one still running
    # the version it started with.
    ran = mac.run(_CHECK, clone, CHECK_S)
    if ran.status == 0:
        return True
    lines = ran.output.strip().splitlines()
    if ran.status is None or not lines:
        _said_failed(mac, _CHECK, ran, CHECK_S)
        return False
    refused(
        mac,
        "settings_do_not_load",
        f"The new version does not load your settings in {clone / MAIN_SETTINGS},"
        " so the service was not restarted and the clone goes back to the"
        f" version it runs. It said: {lines[-1]}",
    )
    return False


def _go_back(mac: Mac, clone: Path, before: str, settings: _Settings | None) -> None:
    # The running service is safe on the old code only until its next start,
    # after a crash or a reboot, which would run whatever the clone holds.
    # So the clone goes back to the commit it was on, with your own file.
    back = _ran(
        mac, ["git", "checkout", "HEAD", "--", MAIN_SETTINGS], clone, GIT_S
    ) and _ran(mac, ["git", "reset", "--keep", before], clone, GIT_S)
    if back and settings is not None:
        back = _wrote_settings(mac, clone, settings.yours, settings.copy)
    if back and _ran(mac, _SYNC, clone, SYNC_S):
        mac.out.write(
            f"The clone at {clone} is back on the version your service runs.\n"
        )


def _pull_keeping_settings(mac: Mac, clone: Path) -> _Settings | None:
    # Your lines are joined with the new version's file before the clone
    # moves, so a clash stops the update with nothing changed. The clone then
    # moves with the file as committed, since a fast-forward will not replace
    # a file with changes, and the joined file is written over it.
    if not _ran(mac, ["git", "fetch"], clone, GIT_S):
        return None
    target = _answer(mac, clone, ["git", "rev-parse", "@{upstream}"])
    folder = _answer(mac, clone, ["git", "rev-parse", "--git-path", _JOIN_FOLDER])
    if target is None or folder is None:
        return None
    settings = _joined_settings(mac, clone, clone / folder.strip(), target.strip())
    if settings is None:
        return None
    moved = _ran(
        mac, ["git", "checkout", "HEAD", "--", MAIN_SETTINGS], clone, GIT_S
    ) and _ran(mac, ["git", "merge", "--ff-only", target.strip()], clone, GIT_S)
    # When the clone did not move, your own file goes back as it was.
    kept = settings.joined if moved else settings.yours
    written = _wrote_settings(mac, clone, kept, settings.copy)
    return settings if written and moved else None


def _joined_settings(
    mac: Mac, clone: Path, folder: Path, target: str
) -> _Settings | None:
    # Git joins files, not text, so the three forms are written to `folder`
    # first: yours, the one your clone is on, and the target's.
    before = _answer(mac, clone, ["git", "show", f"HEAD:{MAIN_SETTINGS}"])
    new = _answer(mac, clone, ["git", "show", f"{target}:{MAIN_SETTINGS}"])
    if before is None or new is None:
        return None
    forms = [folder / name for name in ("yours.toml", "before.toml", "new.toml")]
    try:
        # Yours is read last, right before the clone changes, so an edit made
        # while the new version was fetched is the one kept.
        yours = (clone / MAIN_SETTINGS).read_text(encoding="utf-8")
        folder.mkdir(exist_ok=True)
        for form, text in zip(forms, (yours, before, new), strict=True):
            replace_flushed(form, text.encode())
    except OSError as error:
        refused(
            mac,
            "write_failed",
            f"Your settings could not be copied to {folder}: {error.strerror}.",
        )
        return None
    line = ["git", "merge-file", "-p", *(str(form) for form in forms)]
    joined = mac.run(line, clone, GIT_S)
    if joined.status == 0:
        return _Settings(yours, forms[0], joined.output)
    # Git gives the count of clashes, at most 127, or 255 when it failed.
    if joined.status is not None and joined.status < 128:
        refused(
            mac,
            "settings_clash",
            f"Your settings in {clone / MAIN_SETTINGS} and the new version's"
            " change the same lines, so the clone was not updated. Make those"
            f" lines of yours match the new version's, kept at {forms[2]}, then"
            " update again and set them back.",
        )
        return None
    _said_failed(mac, line, joined, GIT_S)
    return None


def _wrote_settings(mac: Mac, clone: Path, text: str, yours: Path) -> bool:
    try:
        replace_flushed(clone / MAIN_SETTINGS, text.encode())
    except OSError as error:
        refused(
            mac,
            "write_failed",
            f"Your settings could not be written to {clone / MAIN_SETTINGS}:"
            f" {error.strerror}. Your own file is kept at {yours}.",
        )
        return False
    return True


def _answer(mac: Mac, clone: Path, line: list[str]) -> str | None:
    # The output of a git line run in the clone, or None when it failed.
    ran = mac.run(line, clone, GIT_S)
    if ran.status == 0:
        return ran.output
    _said_failed(mac, line, ran, GIT_S)
    return None


def resume(mac: Mac, store: Path) -> int:
    """Leave safe mode: empty the count of starts, then start the service again."""
    cleared = clear_starts(store)
    if cleared is not None:
        return refused(mac, "write_failed", cleared.message)
    mac.out.write("The count of starts is empty.\n")
    return restart(mac)


_SYNC = ["uv", "sync", "--frozen"]
# The updated code's own check of the settings file in the folder it runs in.
_CHECK = ["uv", "run", "--frozen", "lamplighter", "service", "check"]
# The settings file your instance's service reads, in the clone it starts in.
MAIN_SETTINGS = "lamplighter.toml"
# How `git status --porcelain` shows your settings file edited, staged or not.
_EDITED = {f"{letters} {MAIN_SETTINGS}" for letters in (" M", "M ", "MM")}
# Where an update keeps the three forms of your settings it joins, inside
# git's own folder so they are not changes of the clone. Yours stays there
# until the next update, in case the joined file cannot be written back.
_JOIN_FOLDER = "lamplighter-settings-join"


def _protected(home: Path, path: Path) -> bool:
    return any(path.is_relative_to((home / n).resolve()) for n in _PROTECTED)


def _plist(mac: Mac, agent: str) -> Path:
    return plist_path(mac.home, unit(mac.instance, agent))


def _make_log_files(home: Path, instance: Instance, agents: Sequence[str]) -> None:
    # Made before a plist is loaded: launchd puts an agent whose log
    # cannot be opened in its penalty box. Each is yours only.
    folder = home / log_folder(instance)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    for agent in agents:
        path = out_log(home, instance, agent)
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600))
        os.chmod(path, 0o600)


def _installed(mac: Mac) -> tuple[str, ...]:
    return tuple(a for a in agents_of(mac.instance) if _plist(mac, a).exists())


def _chosen(mac: Mac, name: str | None) -> tuple[str, ...] | None:
    installed = _installed(mac)
    if name is None:
        return installed
    agents = agents_named(name)
    if any(agent not in agents_of(mac.instance) for agent in agents):
        why = f"The trial has only its service. {name} is your instance's."
        refused(mac, "not_this_instance", why)
        return None
    if any(agent not in installed for agent in agents):
        install = f"{command_of(mac.instance)} service install"
        refused(mac, "not_installed", f"{name} is not installed: {install}.")
        return None
    return agents


def _is_loaded(mac: Mac, agent: str) -> bool:
    line = print_line(mac.uid, unit(mac.instance, agent))
    return mac.run(line, None, LAUNCHCTL_S).status == 0


def _state(mac: Mac, agent: str) -> str | None:
    # The agent's state, such as `running`, or None when it is not loaded.
    line = print_line(mac.uid, unit(mac.instance, agent))
    printed = mac.run(line, None, LAUNCHCTL_S)
    return None if printed.status != 0 else state_in(printed.output)


def _booted_out(mac: Mac, agent: str) -> bool:
    line = bootout_line(mac.uid, unit(mac.instance, agent))
    if not _ran(mac, line, seconds=BOOTOUT_S):
        return False
    for _ in range(int(GONE_WAIT_S / _GONE_POLL_S)):
        if not _is_loaded(mac, agent):
            return True
        mac.pause(_GONE_POLL_S)
    if not _is_loaded(mac, agent):
        return True
    refused(
        mac,
        "still_loaded",
        f"launchd still had {agent} {GONE_WAIT_S:.0f} seconds after it was"
        " stopped, so nothing more was done.",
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
        refused(
            mac, "program_failed", f"{shown} did not end within {seconds:.0f} seconds."
        )
        return
    if ran.status == CANNOT_RUN:
        # The app shows only these words, so they name the program to look for.
        why = f"{line[0]} could not be run, so {shown} did nothing: {ran.output}."
        refused(mac, "program_failed", why)
        return
    refused(mac, "program_failed", f"{shown} failed with status {ran.status}.")
    if ran.output.strip():
        mac.err.write(f"{ran.output.rstrip()}\n")


def refused(mac: Mac, reason: str, why: str) -> int:
    """Say why a command failed, keep its reason for the JSON form, and give 1."""
    mac.failures.append((reason, why))
    mac.err.write(f"{why}\n")
    return 1


def _listed(done: str, agents: Sequence[str], none: str) -> str:
    return f"{done}: {', '.join(agents)}.\n" if agents else f"{none}\n"
