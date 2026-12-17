"""The ports of this Mac's own services that a wall with loopback keeps shut."""

import ipaddress
import logging
import subprocess
from collections.abc import Callable
from urllib.parse import urlsplit

from lamplighter.app.config import Config
from lamplighter.app.trace_address import trace_url
from lamplighter.core import SCREEN_PORTS

_LSOF_SECONDS = 10
_SCHEME_PORTS = {"http": 80, "https": 443}
_log = logging.getLogger(__name__)


def ports_named(config: Config, trace_port: int | None) -> frozenset[int]:
    """Give the ports on this Mac that the settings send anything to.

    They are the traces store's, each local model's and the screen's,
    whether or not their programs are up now: a run must not take one
    while its program is down. The first two are place settings, the same
    for every config of the settings file, and the screen's are shut even
    while it is off, since another config may turn it on. So one config
    gives the ports for a run on any. `trace_port` is yours, or None.
    """
    # Your trace port and the settings file's both: the viewer is on the
    # old one until its agent starts it again on yours.
    setting = config.traces.phoenix_url
    urls = [setting, trace_url(setting, trace_port)]
    urls.extend(entry.local.base_url for entry in config.models if entry.local)
    ports = {port for url in urls if (port := _local_port(url)) is not None}
    return frozenset({*ports, *SCREEN_PORTS})


def listening_ports_of(output: bytes) -> frozenset[int]:
    """Give the ports in lsof's field output of names, `-Fn`."""
    ports: set[int] = set()
    for line in output.decode(errors="replace").splitlines():
        # Only the name lines; the others name the process and the file.
        if line.startswith("n"):
            _, _, port = line.rpartition(":")
            if port.isdigit():
                ports.add(int(port))
    return frozenset(ports)


def listening_now() -> frozenset[int] | None:
    """Give the ports your processes listen on now, or None when lsof failed.

    It reads every TCP port a process of yours listens on, one
    `n<address>:<port>` line each. That is wider on purpose than the
    programs the service started: Phoenix, the local model and the screen
    are launchd agents of their own, not its children, and no program of
    yours should be reached.
    """
    try:
        done = subprocess.run(
            ["/usr/sbin/lsof", "-nP", "-iTCP", "-sTCP:LISTEN", "-Fn"],
            capture_output=True,
            timeout=_LSOF_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        _log.warning("The listening ports could not be read: %s", error)
        return None
    # lsof says 1 when it found nothing to list, and prints nothing then.
    if done.returncode != 0 and (done.returncode != 1 or done.stdout):
        _log.warning(
            "The listening ports could not be read: lsof ended with %d.",
            done.returncode,
        )
        return None
    return listening_ports_of(done.stdout)


def shut_ports(
    config: Config,
    trace_port: int | None,
    listening: Callable[[], frozenset[int] | None],
) -> tuple[int, ...] | None:
    """Give the ports a wall with loopback shuts, or None when they are not known.

    None means the wall gets no loopback at all: a port of yours left open
    to a run is worse than tests that cannot reach their own server.
    """
    now = listening()
    if now is None:
        return None
    return tuple(sorted(ports_named(config, trace_port) | now))


def _local_port(url: str) -> int | None:
    parts = urlsplit(url)
    host = parts.hostname
    if host is None or not _is_this_mac(host):
        return None
    return parts.port or _SCHEME_PORTS.get(parts.scheme)


def _is_this_mac(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False
