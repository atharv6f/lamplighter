"""Runs the service on a measurement's own settings, without Telegram or the heartbeat.

    uv run python -m scripts.measure.own_service SETTINGS LOGS

It is `lamplighter service run`, built from the same parts, its owner
link's among them, but for four things. The log goes into the LOGS folder,
not the service's own log. The Telegram token and the heartbeat's address
are not read, so a measurement never pings your heartbeat check or sends
on Telegram. No page reader is started. And it is started and stopped by
the measurement, not by launchd. Its secrets are those of the instance
its settings name, as the real command's are.
"""

import os
import signal
import subprocess
import sys
from pathlib import Path

from lamplighter.adapters import SystemClock
from lamplighter.app.config import load_config, read_place
from lamplighter.app.main import (
    config_readers,
    guarded,
    keychain_of,
    link_wired,
    service_parts,
)
from lamplighter.app.model_keys import held_keys
from lamplighter.app.secrets import ENV_KEY, KEY_NAME, key_refusal
from lamplighter.app.service import serve
from lamplighter.app.service_log import log_to_file
from lamplighter.ports import Failure
from scripts.measure.own_config import put_in_use
from scripts.measure.own_settings import REPO_ROOT, Own

# The module that runs the measurement's service.
OWN_SERVICE = "scripts.measure.own_service"
# A stop gets this long to end the service politely before it is killed.
STOP_S = 60


def start_service(own: Own, module: str = OWN_SERVICE) -> subprocess.Popen[bytes]:
    """Start the service on the measurement's settings, logging into its root.

    The settings are put in use on the measurement's store first, unless
    they already are, since the service runs nothing on a store with none.
    `module` is the one that runs the service, this one unless named.
    """
    put_in_use(own)
    line = [sys.executable, "-m", module]
    return subprocess.Popen(
        [*line, str(own.settings), str(own.root / "logs")], cwd=REPO_ROOT
    )


def stop_service(child: subprocess.Popen[bytes]) -> int:
    """Ask the service to stop, as launchd does, and give its exit code."""
    child.send_signal(signal.SIGTERM)
    try:
        return child.wait(STOP_S)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()
        raise SystemExit(f"The service did not stop in {STOP_S} seconds.") from None


def main() -> int:
    """Run the service on the settings named, until it is asked to stop."""
    settings, logs = Path(sys.argv[1]), Path(sys.argv[2])
    # As `lamplighter` does, so no command the service runs is given it.
    os.environ.pop(ENV_KEY, None)
    config = load_config(settings)
    secrets = keychain_of(config)
    key = secrets.get(KEY_NAME)
    if isinstance(key, Failure):
        print(key_refusal(key, KEY_NAME), file=sys.stderr)
        return 1
    os.umask(0o077)
    redaction = guarded(key)
    unlogged = log_to_file(logs, redaction)
    if unlogged is not None:
        print(unlogged, file=sys.stderr)
        return 1
    clock = SystemClock()
    place = read_place(settings)
    # A measurement of the service reads no pages, so it starts no reader.
    readers = config_readers(None)
    parts = service_parts(
        config, place, held_keys(key), secrets, None, None, redaction, clock, readers
    )
    wired = link_wired(parts, config, settings, secrets, redaction, clock)
    if isinstance(wired, Failure):
        print(wired.message, file=sys.stderr)
        return 1
    return serve(config, wired)


if __name__ == "__main__":
    raise SystemExit(main())
