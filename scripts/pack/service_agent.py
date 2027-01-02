"""Writes the file by which macOS runs the service inside the app."""

import plistlib
from pathlib import Path

from lamplighter.app.launchd import (
    EXIT_TIMEOUT_S,
    INSTALLED_SERVICE,
    LAUNCH_AGENTS,
    OPEN_FILES,
    PATH,
    THROTTLE_S,
    UMASK,
)
from scripts.pack.mac_files import APP_ID


def put_agent(contents: Path) -> None:
    """Put the agent's file where macOS looks for an app's own agents.

    It makes the choices a service run from a clone has. It is the same file
    for everybody, so it names no home folder, and the program it starts opens
    its own log.
    """
    agent = {
        "Label": INSTALLED_SERVICE,
        # System Settings shows the agent under the app's name and icon.
        "AssociatedBundleIdentifiers": [APP_ID],
        "BundleProgram": "Contents/Helpers/lamplighter",
        "ProgramArguments": ["lamplighter", "agent"],
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "ThrottleInterval": THROTTLE_S,
        "ExitTimeOut": EXIT_TIMEOUT_S,
        "ProcessType": "Interactive",
        "Umask": UMASK,
        "SoftResourceLimits": {"NumberOfFiles": OPEN_FILES},
        "EnvironmentVariables": {"PATH": PATH},
    }
    folder = contents / LAUNCH_AGENTS
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{INSTALLED_SERVICE}.plist").write_bytes(plistlib.dumps(agent))
