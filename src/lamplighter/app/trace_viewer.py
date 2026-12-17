"""Start the trace viewer in place of this process, on the port in force."""

import os
from pathlib import Path
from typing import NoReturn


def start_viewer(script: Path, port: int | None) -> NoReturn:
    """Run the viewer's start script as this process, on `port` when given.

    Phoenix's launchd agent runs this, so the viewer listens on the port in
    force at each start: a change of your trace port starts it again.
    """
    # An empty folder is the script's own default folder.
    words = [str(script)] if port is None else [str(script), "", str(port)]
    os.execv("/bin/sh", ["/bin/sh", *words])
