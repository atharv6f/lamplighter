"""Where spans go and where the trace viewer listens, on your port when you set one.

The settings file names the trace store's address. Your owner file may
move it to another port, never to another host: the address is then
always 127.0.0.1, so a port you set cannot send a span off this Mac. An
address the settings file puts off this Mac keeps it there, and no port
of yours moves it, so a sink built on it refuses every span as before.
"""

from pathlib import Path

from lamplighter.adapters import local_address
from lamplighter.app.config import Config
from lamplighter.app.owner import read_owner
from lamplighter.ports import Failure


def trace_url(setting: str, port: int | None) -> str:
    """Give the trace store's address: the setting's, on `port` when one is set."""
    if port is None or local_address(setting) is None:
        return setting
    return f"http://127.0.0.1:{port}"


def viewer_port(setting: str, port: int | None) -> int | None:
    """Give the port the trace viewer listens on, or None for its own default.

    It is `port` when set, else the setting's port when the setting is on
    this Mac. A setting off this Mac names no viewer here.
    """
    address = local_address(trace_url(setting, port))
    if address is None:
        return None
    # The address is `http://127.0.0.1:` and the port, checked above.
    return int(address.rpartition(":")[2])


def your_trace_port(config: Config) -> int | None:
    """Give the trace port your owner file sets, or None.

    A file that does not read sets no port, as it sets nothing at the
    service's start.
    """
    owner = read_owner(Path(config.store.dir))
    return None if isinstance(owner, Failure) else owner.trace_port


def your_trace_url(config: Config) -> str:
    """Give the trace store's address on the port your owner file sets, if any."""
    return trace_url(config.traces.phoenix_url, your_trace_port(config))
