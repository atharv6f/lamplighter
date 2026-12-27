"""The accounts of your connectors folder that passed their checks, for a chat."""

from collections.abc import Mapping
from dataclasses import dataclass, field

from lamplighter.app.account_rows import account_rows, accounts_by_id, row_named
from lamplighter.app.connector_approval import read_connector
from lamplighter.app.connector_file import FileLimits, server_names
from lamplighter.app.connector_switches import never_used, read_answers, switched_on
from lamplighter.core import Account, Verdict, escaped
from lamplighter.ports import ConnectorServer, is_account_id


@dataclass(frozen=True, slots=True)
class ReadyServers:
    """The accounts whose files passed all four checks, and a line for each other.

    `accounts` holds whose each account is, and `answers` what you said of its
    tools, for those a run is given.
    """

    servers: tuple[ConnectorServer, ...]
    left_out: tuple[str, ...]
    accounts: Mapping[str, Account] = field(default_factory=dict[str, Account])
    answers: Mapping[str, Mapping[str, Verdict]] = field(
        default_factory=dict[str, Mapping[str, Verdict]]
    )


def ready_servers(own_dir: str, store_dir: str, limits: FileLimits) -> ReadyServers:
    """Read every file of your connectors folder against its approved copy.

    A server whose live tools changed since its review is found only once
    it is first called, since nothing is started here.
    """
    rows = account_rows(own_dir, store_dir, limits)
    if isinstance(rows, str):
        return ReadyServers((), (rows,) if server_names(own_dir) else ())
    servers: list[ConnectorServer] = []
    answers: dict[str, Mapping[str, Verdict]] = {}
    left_out: list[str] = []
    for server in server_names(own_dir):
        if not is_account_id(server):
            left_out.append(f"{escaped(server)}: not a server's name, so never read")
            continue
        if row_named(rows, server) is None:
            # A kill between the two steps of a disconnect leaves its file.
            left_out.append(f"{server}: disconnected, so its file is not used")
            continue
        try:
            found = _read_answered(own_dir, store_dir, server, limits)
        except OSError as error:
            # Your own file, its copy or its switches that this process may
            # not read is said, and the chat starts without its server.
            found = f"{server}: its file, copy or switches not read: {error.strerror}"
        if isinstance(found, str):
            left_out.append(found)
        else:
            servers.append(found[0])
            answers[server] = found[1]
    return ReadyServers(
        tuple(servers), tuple(left_out), accounts_by_id(rows, store_dir), answers
    )


def _read_answered(
    own_dir: str, store_dir: str, server: str, limits: FileLimits
) -> tuple[ConnectorServer, Mapping[str, Verdict]] | str:
    # The approved server with only the tools a run may be given, and what
    # you said of those.
    found = read_connector(own_dir, store_dir, server, limits)
    if isinstance(found, str):
        return found
    answers = read_answers(store_dir, server)
    if isinstance(answers, str):
        return answers
    said: dict[str, Verdict] = {
        tool: answer for tool, answer in answers.items() if answer != "never"
    }
    return switched_on(found, never_used(answers)), said
