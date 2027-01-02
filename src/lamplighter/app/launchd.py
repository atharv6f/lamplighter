"""The launchd agents of the service, Phoenix, the model and the screen."""

import os
import pwd
import re
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, TypedDict

from lamplighter.app.code_place import CODE
from lamplighter.app.config import Instance
from lamplighter.app.service_log import log_folder
from lamplighter.core import Serving

# The service first, so a start brings it up with the others beside it.
AGENTS = ("service", "phoenix", "model", "screen", "screen-candidate")
# What `service stop` and `service start` take. `screen` is both screen
# agents, since the service keeps them serving together.
AGENT_NAMES = ("service", "phoenix", "model", "screen")
# The service's label in the installed app, which its agent's file there has too.
INSTALLED_SERVICE = "io.github.atharv6f.lamplighter.handtest.service"
LAUNCH_AGENTS = Path("Library") / "LaunchAgents"
LAUNCHCTL_S = 10.0
# launchd's own PATH has no Homebrew, and the model's start script needs uv.
PATH = "/opt/homebrew/bin:/usr/bin:/bin"
# Where Homebrew, on Apple's chips and on Intel's, and uv's own installer put uv.
UV_FOLDERS = ("/opt/homebrew/bin", "/usr/local/bin", "~/.local/bin")
# Above the polite stop's own bound of 20 seconds, below Apple's cap of 60.
EXIT_TIMEOUT_S = 30
# launchd's default, written so it is seen.
THROTTLE_S = 10
# Octal 077: what the agents make is yours only.
UMASK = 0o077
# The open files an agent may hold. Well under the cap macOS puts on one
# program (kern.maxfilesperproc), which launchd would refuse to pass.
OPEN_FILES = 10_240
_STATE = re.compile(r"^\s*state = (\S+)\s*$", re.MULTILINE)

# The status of a program that is not there or cannot be run, as a shell gives it.
CANNOT_RUN = 127


@dataclass(frozen=True, slots=True)
class Ran:
    """How a program ended: its exit status, or None when it ran out of time."""

    status: int | None
    output: str


class _RunOptions(TypedDict):
    cwd: Path | None
    stdin: int
    capture_output: bool
    text: Literal[True]
    timeout: float
    check: bool


# Runs a line in a folder, or the current one, within seconds.
type Runner = Callable[[Sequence[str], Path | None, float], Ran]


def run_program(line: Sequence[str], folder: Path | None, seconds: float) -> Ran:
    """Run a line of one of six programs, with no input, within `seconds`.

    It gives the status and the output and errors together. Only `launchctl`,
    `codesign`, `security`, `make`, `git` and `uv` are run, each named here, so no other
    line can start.
    """
    program, args = line[0], list(line[1:])
    try:
        if program == "launchctl":
            done = subprocess.run(["/bin/launchctl", *args], **_quiet(folder, seconds))
        elif program == "codesign":
            done = subprocess.run(
                ["/usr/bin/codesign", *args], **_quiet(folder, seconds)
            )
        elif program == "security":
            done = subprocess.run(
                ["/usr/bin/security", *args], **_quiet(folder, seconds)
            )
        elif program == "make":
            env = _with_your_name()
            done = subprocess.run(
                ["/usr/bin/make", *args], env=env, **_quiet(folder, seconds)
            )
        elif program == "git":
            done = subprocess.run(["git", *args], **_quiet(folder, seconds))
        elif program == "uv":
            env = _where_uv_is()
            done = subprocess.run(["uv", *args], env=env, **_quiet(folder, seconds))
        else:
            raise ValueError(f"{program} is not a program the commands run")
    except subprocess.TimeoutExpired:
        return Ran(None, "")
    except OSError as error:
        return Ran(CANNOT_RUN, error.strerror or "")
    return Ran(done.returncode, done.stdout + done.stderr)


def _where_uv_is() -> dict[str, str]:
    # The Mac app runs these commands with only the system's folders on the
    # PATH, and uv is never in those, so the folders it is installed in are
    # looked in after them. An empty PATH would mean the folder of the run.
    usual = (os.path.expanduser(folder) for folder in UV_FOLDERS)
    path = os.pathsep.join((os.environ.get("PATH") or os.defpath, *usual))
    return {**os.environ, "PATH": path}


def _with_your_name() -> dict[str, str]:
    # The Mac app runs these commands without USER, and XcodeGen, which
    # `make mac-app` runs, stops when it is not there.
    return {**os.environ, "USER": pwd.getpwuid(os.getuid()).pw_name}


def _quiet(folder: Path | None, seconds: float) -> _RunOptions:
    return {
        "cwd": folder,
        "stdin": subprocess.DEVNULL,
        "capture_output": True,
        "text": True,
        "timeout": seconds,
        "check": False,
    }


def agents_of(instance: Instance) -> tuple[str, ...]:
    """Give the agents an instance installs: yours has them all, the trial its service.

    The trial shares your instance's model server and Phoenix, and the installed
    app has no others.
    """
    alone = instance != "main" or CODE.build is not None
    return ("service",) if alone else AGENTS


def unit(instance: Instance, agent: str) -> str:
    """Give the name launchd knows an instance's agent by, the last word of its label.

    Your instance's agents keep their own names. The trial's only agent is
    its service, which takes the instance's name, so its label differs.
    """
    return agent if instance == "main" else instance


def label(unit: str) -> str:
    """Give the label of an agent: a reverse-domain name that is no real domain.

    The installed app's service has the name of the app, which starts it. So it
    and a service run from a clone are never taken for each other.
    """
    if unit == "service" and CODE.build is not None:
        return INSTALLED_SERVICE
    return f"local.lamplighter-handtest.{unit}"


def plist_path(home: Path, unit: str) -> Path:
    """Give where the agent's plist is: yours, or the one the installed app carries."""
    if label(unit) == INSTALLED_SERVICE:
        return CODE.root / "Contents" / LAUNCH_AGENTS / f"{INSTALLED_SERVICE}.plist"
    return home / LAUNCH_AGENTS / f"{label(unit)}.plist"


def out_log(home: Path, instance: Instance, agent: str) -> Path:
    """Give the file that takes the agent's standard output and errors."""
    return home / log_folder(instance) / f"{agent}.out.log"


def service_program(clone: Path) -> list[str]:
    """Give the service's arguments: the clone's own `lamplighter service run`.

    It reads the clone's `lamplighter.toml`, since the agent starts in the clone.
    """
    return [str(clone / ".venv" / "bin" / "lamplighter"), "service", "run"]


def trial_program(clone: Path, settings: Path) -> list[str]:
    """Give the trial service's arguments: the clone's `lamplighter`, on `settings`.

    `settings` is an absolute path, so the agent reads the same file
    wherever it starts.
    """
    lamplighter = str(clone / ".venv" / "bin" / "lamplighter")
    return [lamplighter, "--config", str(settings), "service", "run"]


def phoenix_program(clone: Path) -> list[str]:
    """Give Phoenix's arguments: the clone's `lamplighter traces viewer`.

    It starts the clone's start script on the port in force, read from
    the clone's `lamplighter.toml` and your owner file at each start.
    """
    return [str(clone / ".venv" / "bin" / "lamplighter"), "traces", "viewer"]


def model_program(clone: Path, settings: Path, name: str, weights: Path) -> list[str]:
    """Give the local model's arguments: the start script, its entry and weights."""
    script = clone / "scripts" / "local_model.sh"
    return ["/bin/sh", str(script), str(settings), name, str(weights)]


def agents_named(name: str) -> tuple[str, ...]:
    """Give the agents a name of `AGENT_NAMES` stands for."""
    return ("screen", "screen-candidate") if name == "screen" else (name,)


def screen_program(clone: Path, serving: Serving) -> list[str]:
    """Give a screen agent's arguments: its script, and the config it serves."""
    return ["/bin/sh", str(clone / "scripts" / "screen_agent.sh"), serving]


def agent_plist(
    instance: Instance, agent: str, program: Sequence[str], clone: Path, home: Path
) -> dict[str, object]:
    """Give the instance's agent's plist as the values `plistlib` writes.

    It starts at login and comes back after a crash, but not after an exit
    of 0, which is a polite stop. Its output goes to its own file outside
    Documents, and relative paths start from the clone.
    """
    log = str(out_log(home, instance, agent))
    return {
        "Label": label(unit(instance, agent)),
        "ProgramArguments": list(program),
        "WorkingDirectory": str(clone),
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "ThrottleInterval": THROTTLE_S,
        "ExitTimeOut": EXIT_TIMEOUT_S,
        # Apple's page: the same limits as apps, which is none. "Standard"
        # would slow a run's CPU and disk.
        "ProcessType": "Interactive",
        "Umask": UMASK,
        # launchd starts an agent with 256 open files at most, which one
        # run of the kill tests uses up. The hard limit launchd gives is
        # none, so only the soft one is raised.
        "SoftResourceLimits": {"NumberOfFiles": OPEN_FILES},
        "StandardInPath": "/dev/null",
        "StandardOutPath": log,
        "StandardErrorPath": log,
        "EnvironmentVariables": {"PATH": PATH},
    }


def bootstrap_line(uid: int, plist: Path) -> list[str]:
    """Give the line that loads a plist and starts its agent."""
    return ["launchctl", "bootstrap", f"gui/{uid}", str(plist)]


def bootout_line(uid: int, unit: str) -> list[str]:
    """Give the line that stops an agent and unloads it."""
    return ["launchctl", "bootout", f"gui/{uid}/{label(unit)}"]


def print_line(uid: int, unit: str) -> list[str]:
    """Give the line that shows a loaded agent, and fails for one not loaded."""
    return ["launchctl", "print", f"gui/{uid}/{label(unit)}"]


def start_line(uid: int, unit: str) -> list[str]:
    """Give the line that starts a loaded agent that is not running."""
    return ["launchctl", "kickstart", f"gui/{uid}/{label(unit)}"]


def kickstart_line(uid: int, unit: str) -> list[str]:
    """Give the line that kills a running agent and starts it again."""
    return ["launchctl", "kickstart", "-k", f"gui/{uid}/{label(unit)}"]


def state_in(printed: str) -> str:
    """Give the state `launchctl print` shows, such as `running`, or `unknown`."""
    found = _STATE.search(printed)
    return "unknown" if found is None else found.group(1)
