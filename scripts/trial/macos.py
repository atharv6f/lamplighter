"""Each macOS command the trial's sessions run, and the reading of its answer.

Every command is run through a `Run`, which a test replaces with made-up
answers. Only the programs named here can be run, each at its full path,
so a session runs nothing else.
"""

import re
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path

from lamplighter.app.launchd import Ran

# Runs a command line within seconds, and gives how it ended.
type Run = Callable[[Sequence[str], float], Ran]

TRIAL_LABEL = "local.lamplighter.trial"
# The `lamplighter` command of this checkout, beside its Python.
LAMPLIGHTER = Path(sys.executable).parent / "lamplighter"
_PROGRAMS = {
    "launchctl": "/bin/launchctl",
    "pmset": "/usr/bin/pmset",
    "networksetup": "/usr/sbin/networksetup",
    "ifconfig": "/sbin/ifconfig",
    "footprint": "/usr/bin/footprint",
    "ps": "/bin/ps",
    "lsof": "/usr/sbin/lsof",
    "ioreg": "/usr/sbin/ioreg",
    "security": "/usr/bin/security",
    "lamplighter": str(LAMPLIGHTER),
}
_PID = re.compile(r"^\s*pid = (\d+)\s*$", re.MULTILINE)
_RUNS = re.compile(r"^\s*runs = (\d+)\s*$", re.MULTILINE)
_ARGUMENTS = re.compile(r"^\s*arguments = \{\n(.*?)^\s*\}", re.MULTILINE | re.DOTALL)
_PORT = re.compile(r"^Hardware Port: (.+)\nDevice: (\S+)$", re.MULTILINE)
_POWER = re.compile(r"^Wi-Fi Power \(\S+\): (On|Off)$", re.MULTILINE)
_IDLE = re.compile(r'"HIDIdleTime" = (\d+)')
# `pmset -g sched` writes the year with two digits or four, by the release.
_WAKE = re.compile(
    r"^\s*\[\d+\]\s+wake at (\d\d/\d\d/(?:\d\d){1,2} \d\d:\d\d:\d\d)\b", re.MULTILINE
)
_LSOF_HEADER = "COMMAND "


def run_command(line: Sequence[str], seconds: float) -> Ran:
    """Run one of the programs above with no input, within `seconds`."""
    program = _PROGRAMS.get(line[0])
    if program is None:
        raise ValueError(f"{line[0]} is not a program the trial runs")
    try:
        done = subprocess.run(
            [program, *line[1:]],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=seconds,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return Ran(None, "")
    except OSError as error:
        # The program is not there, or cannot be run.
        return Ran(127, error.strerror or "")
    return Ran(done.returncode, done.stdout + done.stderr)


def print_trial(run: Run, uid: int) -> Ran:
    """Give what `launchctl print` shows of the trial's agent."""
    return run(["launchctl", "print", f"gui/{uid}/{TRIAL_LABEL}"], 10.0)


def pid_in(printed: str) -> int | None:
    """Give the running process's id that `launchctl print` shows, if one runs."""
    found = _PID.search(printed)
    return None if found is None else int(found.group(1))


def runs_in(printed: str) -> int | None:
    """Give how many times launchd has started the job, from `launchctl print`."""
    found = _RUNS.search(printed)
    return int(found.group(1)) if found else None


def arguments_in(printed: str) -> list[str]:
    """Give the program's arguments that `launchctl print` shows, one per line."""
    found = _ARGUMENTS.search(printed)
    if found is None:
        return []
    return [line.strip() for line in found.group(1).splitlines() if line.strip()]


def wifi_device(listed: str) -> str | None:
    """Give the Wi-Fi device of `networksetup -listallhardwareports`, if one."""
    devices = [device for port, device in _PORT.findall(listed) if port == "Wi-Fi"]
    return devices[0] if devices else None


def devices_in(listed: str) -> list[str]:
    """Give every device that `networksetup -listallhardwareports` names."""
    return [device for _, device in _PORT.findall(listed)]


def wifi_power(answer: str) -> bool | None:
    """Read `networksetup -getairportpower`: on, off, or None when it says neither."""
    found = _POWER.search(answer)
    return None if found is None else found.group(1) == "On"


def is_active(answer: str) -> bool:
    """Read `ifconfig <device>`: whether the device is connected to a network."""
    return any(line.strip() == "status: active" for line in answer.splitlines())


def keychain_has(run: Run, service: str, account: str) -> bool:
    """Say whether the Keychain holds the item, never reading its value."""
    # Without -w or -g, `security` prints the item's attributes only.
    line = ["security", "find-generic-password", "-s", service, "-a", account]
    return run(line, 10.0).status == 0


def idle_seconds(answer: str) -> float | None:
    """Read `ioreg -c IOHIDSystem`: the seconds since the last key or pointer input."""
    found = _IDLE.search(answer)
    # The system counts it in nanoseconds.
    return None if found is None else int(found.group(1)) / 1e9


def armed_wakes(answer: str) -> list[datetime]:
    """Read `pmset -g sched`: each wake armed, in the Mac's own clock time.

    It gives every owner's wakes, so a caller looks for its own times among
    them. A wake that also powers the Mac on is another kind of event, and
    is left out.
    """
    wakes: list[datetime] = []
    for text in _WAKE.findall(answer):
        form = "%m/%d/%y %H:%M:%S" if len(text) == 17 else "%m/%d/%Y %H:%M:%S"
        wakes.append(datetime.strptime(text, form))
    return wakes


def rss_in(answer: str) -> int | None:
    """Read `ps -o rss= -p <pid>`: the resident size in KiB, or None for no process."""
    text = answer.strip()
    return int(text) if text.isdigit() else None


def open_files_in(answer: str, pid: int) -> int | None:
    """Read `lsof -p <pid>`: how many lines of the process it lists, or None for none.

    Its folder, its program and the files it maps are lines too, a steady
    number. Only lines whose second column is the pid are counted, so the
    column names and any warning are not.
    """
    lines = answer.splitlines()
    if not lines or not lines[0].startswith(_LSOF_HEADER):
        return None
    return sum(1 for line in lines[1:] if line.split()[1:2] == [str(pid)])


def footprint_file(run: Run, pid: int) -> str | None:
    """Give the text of the file footprint writes for the process, if it wrote one."""
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "footprint.json"
        line = ["footprint", "-p", str(pid), "-f", "bytes", "-j", str(file)]
        if run(line, 60.0).status != 0 or not file.is_file():
            return None
        return file.read_text()
