"""What your folder and the store hold of each account, read at one time.

Nothing here calls a server or reads the Keychain.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from lamplighter.app.account_rows import AccountRow, account_rows, accounts_by_id
from lamplighter.app.connector_approval import ApprovedCopy, copy_path, read_copy
from lamplighter.app.connector_file import (
    FileLimits,
    MappingFile,
    mapping_bytes,
    read_mapping,
    server_names,
    service_of_file,
)
from lamplighter.app.connector_switches import Answers, read_answers
from lamplighter.core import Account, escaped
from lamplighter.ports import is_account_id
from lamplighter.ports.owner_link import Refusal, refusal


@dataclass(frozen=True)
class ServerFiles:
    """The files of one account, each read or with the line that says why it does not.

    `text` is your mapping file's bytes, or None when it is not there to read.
    `mapping` is that file read. `copy` is the approved copy, None when there
    is none. `answers` is what you said of its tools. `account` is whose it is
    and what you chose for it. `unread` is the line that says your choices do
    not read, and `account` then holds none of them.
    """

    server: str
    text: bytes | None
    mapping: MappingFile | str
    copy: ApprovedCopy | None | str
    answers: Answers | str
    account: Account
    unread: str | None


def folder_files(
    own_dir: str, store_dir: str, limits: FileLimits
) -> tuple[ServerFiles, ...]:
    """Read the files of each account you have.

    A file not named as a server is never read, and `connectors list` says so
    at the Mac. One of an account you disconnected is no account.
    """
    accounts, unread = _accounts(own_dir, store_dir, limits)
    return tuple(
        _files(own_dir, store_dir, limits, accounts[name], unread)
        for name in server_names(own_dir)
        if name in accounts
    )


def named_files(
    own_dir: str, store_dir: str, server: str, limits: FileLimits
) -> ServerFiles | Refusal:
    """Read the files of the account a call names, or refuse a name that is none's."""
    accounts, unread = _accounts(own_dir, store_dir, limits)
    if server not in accounts or server not in server_names(own_dir):
        return refusal("no_such", f"No connector is named {escaped(server)}.")
    return _files(own_dir, store_dir, limits, accounts[server], unread)


def _accounts(
    own_dir: str, store_dir: str, limits: FileLimits
) -> tuple[Mapping[str, Account], str | None]:
    # Where your choices do not read, each account is shown with none of them,
    # and the line that says so holds every one back.
    rows = account_rows(own_dir, store_dir, limits)
    if not isinstance(rows, str):
        return accounts_by_id(rows, store_dir), None
    plain = tuple(
        AccountRow(name, service_of_file(own_dir, name, limits))
        for name in server_names(own_dir)
        if is_account_id(name)
    )
    return accounts_by_id(plain, store_dir), rows


def _files(
    own_dir: str,
    store_dir: str,
    limits: FileLimits,
    account: Account,
    unread: str | None,
) -> ServerFiles:
    server = account.id
    try:
        text = mapping_bytes(own_dir, server)
    except OSError as error:
        text = f"{server}: its file could not be read: {error.strerror}"
    return ServerFiles(
        server=server,
        text=None if isinstance(text, str) else text,
        mapping=text if isinstance(text, str) else read_mapping(server, text, limits),
        copy=_copy(store_dir, server),
        answers=_said(store_dir, server),
        account=account,
        unread=unread,
    )


def _copy(store_dir: str, server: str) -> ApprovedCopy | None | str:
    path = copy_path(store_dir, server)
    try:
        text = path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as error:
        return f"{server}: its approved copy could not be read: {error.strerror}"
    found = read_copy(server, text)
    return found if found is not None else f"{server}: its approved copy does not read"


def _said(store_dir: str, server: str) -> Answers | str:
    try:
        return read_answers(store_dir, server)
    except OSError as error:
        return f"{server}: its switches could not be read: {error.strerror}"
