"""The `check` session: is the Mac set up for the trial's other sessions?

Each check reads only, and a failed one says the line that fixes it. It
changes nothing on the Mac.
"""

import asyncio
import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from lamplighter.adapters.owner_socket_server import MAX_PATH_BYTES, SOCKET_FILE
from lamplighter.app.owner import OWNER_FILE, read_owner
from lamplighter.app.secrets import KEY_NAME
from lamplighter.app.telegram_pair import TOKEN_NAME, add_token
from lamplighter.app.trial_secrets import keychain_service
from lamplighter.ports import Failure
from scripts.trial.clocks import Clocks, clocks_wrong, over_a_timer
from scripts.trial.config_in_use import NotInUse
from scripts.trial.macos import (
    Run,
    arguments_in,
    devices_in,
    footprint_file,
    is_active,
    keychain_has,
    pid_in,
    print_trial,
    wifi_device,
    wifi_power,
)

# The timer the clocks are read over, and how far each may be from it.
TIMER_S = 60.0
CLOCK_SLACK_S = 2.0
SETTINGS = ("trial.toml", "trial-local.toml")


@dataclass(frozen=True, slots=True)
class Mac:
    """What the checks read: the Mac's commands, your user id, the clone and the store.

    `alive` says whether a process id can be signalled, as `kill -0` does,
    and `in_use` why runs would not all take the config a settings file
    makes, or None when they would.
    """

    run: Run
    uid: int
    clone: Path
    store: Path
    alive: Callable[[int], bool]
    clocks: Callable[[], Clocks]
    in_use: Callable[[Path], NotInUse | None]


@dataclass(frozen=True, slots=True)
class Checked:
    """One check: its name, what it found, and, when it failed, the fix."""

    name: str
    found: str
    fix: str | None = None


def run_checks(mac: Mac) -> Iterator[Checked]:
    """Run every check, in order, giving each one's result as it ends.

    The caller writes each to the report then, so a session stopped part
    way keeps the checks it finished.
    """
    pid = pid_in(print_trial(mac.run, mac.uid).output)
    yield instance(mac)
    yield config(mac)
    yield keychain(mac)
    yield bot(mac)
    yield model_server(mac)
    yield kill(mac, pid)
    yield sleep(mac)
    yield wifi(mac)
    yield memory(mac, pid)
    yield asyncio.run(clocks(mac))
    yield socket(mac)


def instance(mac: Mac) -> Checked:
    """The trial's agent is loaded, on one of this clone's trial settings files."""
    printed = print_trial(mac.run, mac.uid)
    if printed.status != 0:
        return Checked("instance", "not installed", _install(mac))
    arguments = arguments_in(printed.output)
    # Resolved, as the settings path the agent was installed with may be
    # spelled another way, or go through a link.
    settings = [(mac.clone / name).resolve() for name in SETTINGS]
    at = arguments.index("--config") + 1 if "--config" in arguments else None
    if (
        at is None
        or at >= len(arguments)
        or Path(arguments[at]).resolve() not in settings
    ):
        return Checked("instance", f"runs {' '.join(arguments)}", _install(mac))
    return Checked("instance", f"installed on {arguments[at]}")


def _install(mac: Mac) -> str:
    return f"lamplighter --config {mac.clone / 'trial-local.toml'} service install"


def config(mac: Mac) -> Checked:
    """Every run takes the config one of this clone's trial settings files makes.

    It names which, as each session puts the trial on one file and stops
    when the other's config is in use. Each session installs its own
    file, so the file the trial runs on now is not compared.
    """
    wrong = {name: mac.in_use(mac.clone / name) for name in SETTINGS}
    for name, why in wrong.items():
        if why is None:
            return Checked("config", f"in use: the one {name} makes")
    # A file whose config is in use says what else is wrong, a rollout;
    # with neither in use, the fix puts the local one in, as `_install`.
    found = [why for why in wrong.values() if why is not None and why.in_rollout]
    shown = found[0] if found else wrong["trial-local.toml"]
    assert shown is not None
    return Checked("config", shown.why, shown.fix)


def keychain(mac: Mac) -> Checked:
    """The key is read as the service reads it, and the trial's bot token is there."""
    settings = str(mac.clone / "trial.toml")
    key = mac.run(["lamplighter", "--config", settings, "secrets", "check"], 60.0)
    if key.status != 0:
        fix = "lamplighter secrets check, then add the key as it says"
        return Checked("keychain", f"{KEY_NAME} not read", fix)
    if not keychain_has(mac.run, keychain_service("trial"), TOKEN_NAME):
        fix = add_token(keychain_service("trial"))
        return Checked("keychain", f"no {TOKEN_NAME} for the trial", fix)
    return Checked("keychain", f"{KEY_NAME} and the trial's {TOKEN_NAME} are there")


def bot(mac: Mac) -> Checked:
    """The trial's bot is paired: its store's owner file names your Telegram account."""
    fix = f"lamplighter --config {mac.clone / 'trial.toml'} telegram pair"
    owner = read_owner(mac.store)
    if isinstance(owner, Failure):
        return Checked("bot", owner.message, fix)
    if owner.telegram_user_id is None:
        return Checked("bot", f"no phone paired in {mac.store / OWNER_FILE}", fix)
    return Checked("bot", "paired")


def model_server(mac: Mac) -> Checked:
    """The model on the Mac answers its health check."""
    settings = str(mac.clone / "trial-local.toml")
    listed = mac.run(["lamplighter", "--config", settings, "models"], 60.0).output
    lines = [line for line in listed.splitlines() if line.startswith("local ")]
    if len(lines) != 1 or not lines[0].endswith("  up"):
        fix = "lamplighter service start model, on your own instance"
        return Checked("model server", "not up", fix)
    return Checked("model server", "up")


def kill(mac: Mac, pid: int | None) -> Checked:
    """The trial's process can be signalled by you, as the kills need."""
    if pid is None:
        return Checked("kill", "no process runs", _install(mac))
    if not mac.alive(pid):
        return Checked("kill", f"process {pid} cannot be signalled", _install(mac))
    return Checked("kill", f"process {pid} can be signalled")


def sleep(mac: Mac) -> Checked:
    """The Mac's log of sleeps, and its armed wakes, can be read."""
    for words in (["-g", "log"], ["-g", "sched"]):
        if mac.run(["pmset", *words], 120.0).status != 0:
            return Checked("sleep", f"pmset {' '.join(words)} fails", "none known")
    return Checked("sleep", "pmset's log and armed wakes read")


def wifi(mac: Mac) -> Checked:
    """Wi-Fi is on and is the only network, so switching it off cuts the Mac off."""
    listed = mac.run(["networksetup", "-listallhardwareports"], 10.0).output
    device = wifi_device(listed)
    if device is None:
        return Checked("wifi", "no Wi-Fi device", "none known")
    power = mac.run(["networksetup", "-getairportpower", device], 10.0).output
    if wifi_power(power) is not True:
        return Checked("wifi", f"{device} is not on", "switch Wi-Fi on")
    active = [d for d in devices_in(listed) if is_active(_ifconfig(mac, d))]
    if device not in active:
        return Checked("wifi", f"{device} joins no network", "join a Wi-Fi network")
    if active != [device]:
        fix = "unplug every other network"
        return Checked("wifi", f"active: {', '.join(active) or 'none'}", fix)
    return Checked("wifi", f"{device} is on and the only network")


def _ifconfig(mac: Mac, device: str) -> str:
    return mac.run(["ifconfig", device], 10.0).output


def memory(mac: Mac, pid: int | None) -> Checked:
    """`footprint` writes its file for the trial's process; its fields are named."""
    if pid is None:
        return Checked("memory", "no process runs", _install(mac))
    text = footprint_file(mac.run, pid)
    if text is None:
        return Checked("memory", "footprint wrote no file", "none known")
    try:
        written: object = json.loads(text)
    except ValueError:
        written = None
    if not isinstance(written, dict):
        return Checked("memory", "footprint's file holds no object", "none known")
    fields = cast(dict[str, object], written)
    return Checked("memory", f"fields: {', '.join(sorted(fields))}")


async def clocks(mac: Mac) -> Checked:
    """Over a timer with no sleep, every clock moves with it, and it fires on time."""
    reading = await over_a_timer(TIMER_S, mac.clocks)
    moved = ", ".join(f"{name} {s:.1f} s" for name, s in reading.moved.items())
    wrong = clocks_wrong(reading, TIMER_S, CLOCK_SLACK_S)
    if wrong:
        return Checked("clocks", "; ".join(wrong), "keep the Mac awake and run again")
    return Checked("clocks", f"{moved}, timer {reading.waited:.1f} s")


def socket(mac: Mac) -> Checked:
    """The trial's socket path fits the system's limit."""
    size = len(bytes(mac.store / SOCKET_FILE))
    if size > MAX_PATH_BYTES:
        return Checked("socket", f"{size} bytes", "a shorter home folder path")
    return Checked("socket", f"{size} bytes of {MAX_PATH_BYTES}")
