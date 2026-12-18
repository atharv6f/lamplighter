"""The servers of your connectors folder that passed their checks, for a chat."""

from dataclasses import dataclass

from lamplighter.app.connector_approval import read_connector
from lamplighter.app.connector_file import SERVER_NAME, FileLimits, server_names
from lamplighter.app.connector_switches import read_switched_off, switched_on
from lamplighter.core import escaped
from lamplighter.ports import ConnectorServer


@dataclass(frozen=True, slots=True)
class ReadyServers:
    """The servers whose files passed all four checks, and a line for each other."""

    servers: tuple[ConnectorServer, ...]
    left_out: tuple[str, ...]


def ready_servers(own_dir: str, store_dir: str, limits: FileLimits) -> ReadyServers:
    """Read every file of your connectors folder against its approved copy.

    A server whose live tools changed since its review is found only once
    it is first called, since nothing is started here.
    """
    servers: list[ConnectorServer] = []
    left_out: list[str] = []
    for server in server_names(own_dir):
        if SERVER_NAME.fullmatch(server) is None:
            left_out.append(f"{escaped(server)}: not a server's name, so never read")
            continue
        try:
            found = _read_switched(own_dir, store_dir, server, limits)
        except OSError as error:
            # Your own file, its copy or its switches that this process may
            # not read is said, and the chat starts without its server.
            found = f"{server}: its file, copy or switches not read: {error.strerror}"
        if isinstance(found, str):
            left_out.append(found)
        else:
            servers.append(found)
    return ReadyServers(tuple(servers), tuple(left_out))


def _read_switched(
    own_dir: str, store_dir: str, server: str, limits: FileLimits
) -> ConnectorServer | str:
    # The approved server with only the tools you left on.
    found = read_connector(own_dir, store_dir, server, limits)
    if isinstance(found, str):
        return found
    off = read_switched_off(store_dir, server)
    if isinstance(off, str):
        return off
    return switched_on(found, off)
