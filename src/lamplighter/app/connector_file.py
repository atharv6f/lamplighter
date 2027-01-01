"""Reads a connector's mapping file, and checks it by the tables of its keys.

These are the first three checks of a mapping file: the TOML and its
keys, the server and its sign-in, and the sets and rows. The fourth,
against the copy you approved, needs the server's tools, so it is in
`connector_approval.py`. A file that fails a check gives one line that
says where and what, and its server is left out.
"""

import math
import re
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast, get_args
from urllib.parse import urlsplit

from lamplighter.adapters import flush_folder, replace_flushed
from lamplighter.app.json_depth import deeper_than
from lamplighter.core import escaped
from lamplighter.ports import (
    ActionClass,
    ConfirmRule,
    ConnectorSet,
    HttpServer,
    JsonObject,
    JsonValue,
    LookUp,
    NoSignIn,
    OAuthSignIn,
    SendRule,
    ServerTransport,
    SignIn,
    StaticSignIn,
    StdioServer,
    UndoRule,
    is_account_id,
    is_hash,
)

_SET_NAME = re.compile(r"[a-z][a-z0-9]{0,15}")
# A row's name joins the server's after `__`, so it holds no `__` itself,
# and a model name splits at its first `__` into the server and the row.
_ROW_NAME = re.compile(r"[a-z][a-z0-9_]{0,46}")
_VARIABLE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
# The model name's limit, which OpenAI's chat format sets, and so the local
# model's server.
_MOST_MODEL_NAME = 64
_CLASSES: tuple[str, ...] = get_args(ActionClass.__value__)
_TOP_KEYS = frozenset({"v", "server", "set", "tool"})
_SERVER_KEYS = frozenset(
    {
        "service",
        "transport",
        "url",
        "command",
        "command_sha256",
        "token_env",
        "env",
        "timeout_seconds",
        "sign_in",
        "confirm",
    }
)
_CONFIRM_KEYS = frozenset({"field", "yes"})
# A form's field and its value are short words; a long one is a mistake.
_MOST_CONFIRM_CHARS = 64
_STDIO_KEYS = frozenset({"command", "command_sha256", "token_env", "env"})
_OAUTH_KEYS = frozenset(
    {
        "issuer",
        "authorization_endpoint",
        "token_endpoint",
        "revocation_endpoint",
        "registration_endpoint",
        "resource",
        "scopes",
        "client",
        "client_secret",
        "redirect_port",
        "redirect_host",
        "extra_authorization",
    }
)
_SIGN_IN_KEYS = _OAUTH_KEYS | {"kind", "expires"}
_SET_KEYS = frozenset({"name", "about", "by_hand"})
_TOOL_KEYS = frozenset(
    {
        "name",
        "server_tool",
        "set",
        "class",
        "seen_by_others",
        "fixed",
        "drop",
        "output_cap",
        "target",
        "named_by",
        "most_items",
        "undo",
        "sends",
        "sheet_into",
    }
)
_LOOK_UP_KEYS = frozenset({"look_up", "query", "name_line", "place_line"})
_SENDS_KEYS = frozenset({"to", "texts"}) | _LOOK_UP_KEYS
# The most items a file may let a list argument hold.
_MOST_ITEMS = 10_000
_UNDO_KEYS = frozenset(
    {"tool", "fixed", "from_arguments", "from_result", "from_result_items", "note"}
)
# The variables the launcher sets itself, so a file cannot set them.
_LAUNCHER_VARIABLES = frozenset({"HOME", "TMPDIR", "PATH", "LC_ALL"})
# The parameters the sign-in puts in the authorization URL itself.
_SIGN_IN_PARAMETERS = frozenset(
    {
        "response_type",
        "client_id",
        "redirect_uri",
        "scope",
        "state",
        "code_challenge",
        "code_challenge_method",
        "resource",
    }
)
_DEFAULT_TIMEOUT_S = 120
_MOST_TIMEOUT_S = 600
# A file nests a few tables, and a fixed value a few more. The bound keeps
# every later walk of the file well inside Python's own stack.
_MOST_NESTING = 32
_LEAST_OUTPUT_CAP = 1_000


class _Refused(Exception):
    """One check failed: where in the file, and what is wrong there."""

    def __init__(self, where: str, what: str) -> None:
        super().__init__(f"{where}: {what}")


@dataclass(frozen=True, slots=True)
class FileLimits:
    """What a file is checked against, beside itself.

    `output_cap_chars` is the settings' cap, the most a row may take.
    `bench_python` and `bench_server` are the only program and script a
    server with no sign-in may run: the bench's made-up server.
    """

    output_cap_chars: int
    bench_python: str
    bench_server: str


@dataclass(frozen=True, slots=True)
class MappedRow:
    """One row of a file that passed its first three checks, not yet narrowed."""

    model_name: str
    server_tool: str
    set_name: str
    action_class: ActionClass
    seen_by_others: bool
    fixed: JsonObject
    drop: tuple[str, ...]
    output_cap: int
    target: tuple[str, ...]
    most_items: Mapping[str, int]
    undo: UndoRule | None
    sends: SendRule | None
    named_by: str | None = None
    sheet_into: str | None = None


@dataclass(frozen=True, slots=True)
class MappingFile:
    """A mapping file that passed its first three checks.

    `server` is the id of one account, as `gmail2`. `service` is the app it
    is an account of, as `gmail`, and is the id itself in a file that names
    none.
    """

    server: str
    service: str
    transport: ServerTransport
    sign_in: SignIn
    timeout_seconds: int
    sets: tuple[ConnectorSet, ...]
    rows: tuple[MappedRow, ...]
    confirm: ConfirmRule | None


def mapping_path(own_dir: str, server: str) -> Path:
    """Give the place of a server's mapping file in your own folder."""
    return Path(own_dir) / "connectors" / f"{server}.toml"


def add_mapping(own_dir: str, server: str, text: bytes) -> None:
    """Write a new mapping file into your folder, whole."""
    path = mapping_path(own_dir, server)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    replace_flushed(path, text)


def set_mapping_aside(own_dir: str, server: str) -> None:
    """Take a server's mapping file off the list, and keep it as `.toml.removed`.

    You may have written it by hand, so it is never deleted. One set aside
    before is replaced.
    """
    path = mapping_path(own_dir, server)
    path.replace(path.with_name(f"{path.name}.removed"))
    flush_folder(path.parent)


def ids_with_a_file(own_dir: str) -> frozenset[str]:
    """Give each name a file has or had: one in use, or one set aside."""
    aside = Path(own_dir) / "connectors"
    removed = (
        path.name.removesuffix(".toml.removed") for path in aside.glob("*.toml.removed")
    )
    return frozenset((*server_names(own_dir), *removed))


def server_names(own_dir: str) -> list[str]:
    """Give the name of each file in your connectors folder, without `.toml`, sorted.

    A name may not be a server's: each caller checks it before reading.
    """
    folder = Path(own_dir) / "connectors"
    if not folder.is_dir():
        return []
    return sorted(path.stem for path in folder.glob("*.toml"))


def mapping_bytes(own_dir: str, server: str) -> bytes | str:
    """Give the bytes of a server's mapping file, or the line that says there are none.

    A name that is not a server's is refused before any path is made of it.
    """
    if not is_account_id(server):
        return f"{escaped(server)} is not a server's name."
    path = mapping_path(own_dir, server)
    if not path.is_file():
        return f"There is no connectors/{server}.toml in your folder."
    return path.read_bytes()


def service_of_file(own_dir: str, server: str, limits: FileLimits) -> str:
    """Give the app a file's account is of: the file's name when it can't be read."""
    try:
        text = mapping_bytes(own_dir, server)
    except OSError:
        return server
    mapping = text if isinstance(text, str) else read_mapping(server, text, limits)
    return server if isinstance(mapping, str) else mapping.service


def read_mapping(server: str, text: bytes, limits: FileLimits) -> MappingFile | str:
    """Run the first three checks on a file's bytes.

    Gives the file's records, or the one line that refuses it, in the form
    `connectors/<server>.toml: <where>: <what>.`
    """
    try:
        return _mapping(server, text, limits)
    except _Refused as refused:
        # A key or a value of the file may hold a line break or a control
        # character, and the line is one line wherever it is shown.
        return escaped(f"connectors/{server}.toml: {refused}.")


def _mapping(server: str, text: bytes, limits: FileLimits) -> MappingFile:
    if not is_account_id(server):
        raise _Refused("the file's name", "a server's name is a-z and 0-9, up to 16")
    top = _parsed(text)
    _known_keys(top)
    table = _table(top.get("server"), "server")
    service = _service(server, table)
    transport = _transport(table, limits)
    sign_in = _sign_in(_table(table.get("sign_in"), "server.sign_in"), transport)
    _check_token_env(transport, sign_in, limits)
    timeout = _whole(table, "timeout_seconds", "server", 1, _MOST_TIMEOUT_S)
    names = _SetNames(server, service)
    rows = _rows(names, top.get("tool"), limits)
    sets = _sets(names, top.get("set"), rows)
    confirm = None if "confirm" not in table else _confirm(table["confirm"])
    return MappingFile(
        server=server,
        service=service,
        transport=transport,
        sign_in=sign_in,
        timeout_seconds=_DEFAULT_TIMEOUT_S if timeout is None else timeout,
        sets=sets,
        rows=rows,
        confirm=confirm,
    )


@dataclass(frozen=True, slots=True)
class _SetNames:
    """Gives the full name of each set of an account.

    The set named after the app is the account's own, so its full name is
    the account's id, as `gmail2`, and any other is `github2.review`.
    """

    server: str
    service: str

    def full(self, name: str) -> str:
        return self.server if name == self.service else f"{self.server}.{name}"


def _service(server: str, table: dict[str, Any]) -> str:
    service = table.get("service", server)
    if not isinstance(service, str) or not is_account_id(service):
        raise _Refused("server.service", "must be a-z and 0-9, up to 16")
    return service


# Check 1: the TOML, its version, and its keys.


def _parsed(text: bytes) -> dict[str, Any]:
    try:
        top = tomllib.loads(text.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise _Refused("the file", f"it is not TOML ({type(error).__name__})") from None
    except RecursionError:
        raise _Refused("the file", "it nests too deep to read") from None
    if deeper_than(top, _MOST_NESTING):
        raise _Refused("the file", f"it nests more than {_MOST_NESTING} deep")
    version = top.get("v")
    if type(version) is not int or version != 1:
        raise _Refused("v", "must be 1")
    return top


def _known_keys(top: dict[str, Any]) -> None:
    # Every key is checked before any value, so a typo is named first,
    # never read as a missing key.
    _only(top, _TOP_KEYS, "the file")
    server = _table(top.get("server"), "server")
    _only(server, _SERVER_KEYS, "server")
    _only(
        _table(server.get("sign_in"), "server.sign_in"), _SIGN_IN_KEYS, "server.sign_in"
    )
    if "confirm" in server:
        _only(
            _table(server["confirm"], "server.confirm"),
            _CONFIRM_KEYS,
            "server.confirm",
        )
    for place, entry in enumerate(_tables(top.get("set", []), "set"), 1):
        _only(entry, _SET_KEYS, f"set {place}")
    for place, entry in enumerate(_tables(top.get("tool", []), "tool"), 1):
        _only(entry, _TOOL_KEYS, f"tool {place}")
        if "sends" in entry:
            where = f"tool {place}.sends"
            _only(_table(entry["sends"], where), _SENDS_KEYS, where)
        if "undo" in entry:
            _only(
                _table(entry["undo"], f"tool {place}.undo"),
                _UNDO_KEYS,
                f"tool {place}.undo",
            )


def _only(table: Mapping[str, Any], keys: frozenset[str], where: str) -> None:
    for key in table:
        if key not in keys:
            raise _Refused(where, f"{key} is not a key of this table")


# Check 2: the server and its sign-in.


def _transport(table: dict[str, Any], limits: FileLimits) -> ServerTransport:
    kind = table.get("transport")
    if kind == "http":
        _refuse_keys(table, _STDIO_KEYS, "server", "for transport stdio only")
        return HttpServer(kind="http", url=_https(table, "url", "server"))
    if kind == "stdio":
        _refuse_keys(table, {"url"}, "server", "for transport http only")
        return _stdio(table)
    raise _Refused("server.transport", "must be stdio or http")


def _stdio(table: dict[str, Any]) -> StdioServer:
    command = _texts(table, "command", "server", 1, 64)
    if command is None:
        raise _Refused("server.command", "is missing")
    if not Path(command[0]).is_absolute() or not Path(command[0]).is_file():
        raise _Refused("server.command", "its first text must be the path of a file")
    if any("\0" in text for text in command):
        raise _Refused("server.command", "a program's arguments hold no NUL")
    digest = table.get("command_sha256")
    if not isinstance(digest, str) or not is_hash(digest):
        raise _Refused("server.command_sha256", "must be a SHA-256 in lowercase hex")
    token_env = table.get("token_env")
    if token_env is not None and not _may_set(token_env):
        raise _Refused("server.token_env", "must be a variable the launcher leaves")
    env = _env(table.get("env", {}), cast(str | None, token_env))
    return StdioServer("stdio", command, digest, cast(str | None, token_env), env)


def _env(given: object, token_env: str | None) -> dict[str, str]:
    env = _table(given, "server.env")
    for name, value in env.items():
        if not _may_set(name) or name == token_env:
            raise _Refused("server.env", f"{name} is not a variable it may set")
        if not isinstance(value, str) or "\0" in value:
            raise _Refused(f"server.env.{name}", "must be a text")
    return cast(dict[str, str], env)


def _may_set(name: object) -> bool:
    return (
        isinstance(name, str)
        and _VARIABLE.fullmatch(name) is not None
        and name not in _LAUNCHER_VARIABLES
    )


def _sign_in(table: dict[str, Any], transport: ServerTransport) -> SignIn:
    kind = table.get("kind")
    if kind not in ("oauth", "static", "none"):
        raise _Refused("server.sign_in.kind", "must be oauth, static or none")
    if kind == "oauth":
        if transport.kind != "http":
            raise _Refused("server.sign_in.kind", "a local server takes static or none")
        return _oauth(table, transport.url)
    _refuse_keys(table, _OAUTH_KEYS, "server.sign_in", "for kind oauth only")
    if kind == "static":
        # It once said whether to ask for the token's last day. Files that
        # hold it still read, so no account has to be connected again.
        _flag(table, "expires", "server.sign_in")
        return StaticSignIn("static")
    _refuse_keys(table, {"expires"}, "server.sign_in", "for kind static only")
    if transport.kind != "stdio":
        raise _Refused("server.sign_in.kind", "none is for the bench's servers only")
    return NoSignIn("none")


def _oauth(table: dict[str, Any], url: str) -> OAuthSignIn:
    where = "server.sign_in"
    _refuse_keys(table, {"expires"}, where, "for kind static only")
    client = table.get("client")
    if client not in ("typed", "dynamic"):
        raise _Refused(f"{where}.client", "must be typed or dynamic")
    registration = _optional_https(table, "registration_endpoint", where)
    if (registration is None) != (client == "typed"):
        raise _Refused(f"{where}.registration_endpoint", "goes with client dynamic")
    if client == "dynamic":
        _refuse_keys(table, {"client_secret"}, where, "for client typed only")
    resource = _https(table, "resource", where)
    if resource != url:
        raise _Refused(f"{where}.resource", "must be the server's url")
    return OAuthSignIn(
        kind="oauth",
        issuer=_https(table, "issuer", where),
        authorization_endpoint=_https(table, "authorization_endpoint", where),
        token_endpoint=_https(table, "token_endpoint", where),
        revocation_endpoint=_optional_https(table, "revocation_endpoint", where),
        registration_endpoint=registration,
        resource=resource,
        scopes=_scopes(table),
        client=client,
        client_secret=_flag(table, "client_secret", where) is True,
        redirect_port=_redirect_port(table),
        redirect_host=_redirect_host(table),
        extra_authorization=_extra_authorization(table),
    )


def _scopes(table: dict[str, Any]) -> tuple[str, ...]:
    scopes = _texts(table, "scopes", "server.sign_in", 1, 32)
    if scopes is None:
        raise _Refused("server.sign_in.scopes", "is missing")
    if any(not scope or " " in scope for scope in scopes):
        # The sign-in sends them joined by spaces.
        raise _Refused("server.sign_in.scopes", "a scope holds no space")
    return scopes


def _redirect_port(table: dict[str, Any]) -> int:
    port = table.get("redirect_port")
    if type(port) is not int or not (port == 0 or 1024 <= port <= 65535):
        raise _Refused("server.sign_in.redirect_port", "must be 0, or 1024 to 65535")
    return port


def _redirect_host(table: dict[str, Any]) -> Literal["127.0.0.1", "localhost"]:
    host = table.get("redirect_host", "127.0.0.1")
    if host == "127.0.0.1" or host == "localhost":
        return host
    raise _Refused("server.sign_in.redirect_host", "must be 127.0.0.1 or localhost")


def _extra_authorization(table: dict[str, Any]) -> dict[str, str]:
    where = "server.sign_in.extra_authorization"
    extra = _table(table.get("extra_authorization", {}), where)
    if len(extra) > 8:
        raise _Refused(where, "holds at most 8 parameters")
    for name, value in extra.items():
        if name in _SIGN_IN_PARAMETERS or not name:
            raise _Refused(where, f"{name or 'an empty name'} is set by the sign-in")
        if not isinstance(value, str):
            raise _Refused(f"{where}.{name}", "must be a text")
    return cast(dict[str, str], extra)


def _confirm(given: object) -> ConfirmRule:
    table = _table(given, "server.confirm")
    return ConfirmRule(
        field=_confirm_word(table, "field"), yes=_confirm_word(table, "yes")
    )


def _confirm_word(table: dict[str, Any], key: str) -> str:
    # Printable ASCII only, since the word is shown in every question it
    # answers and sent to the server as it is. A space at either end would
    # not show in the question, so it is refused.
    word = table.get(key)
    if (
        not isinstance(word, str)
        or not 1 <= len(word) <= _MOST_CONFIRM_CHARS
        or not all(" " <= character <= "~" for character in word)
        or word != word.strip(" ")
    ):
        raise _Refused(
            f"server.confirm.{key}",
            f"must be 1 to {_MOST_CONFIRM_CHARS} printable ASCII characters,"
            " with no space at either end",
        )
    return word


def _check_token_env(
    transport: ServerTransport, sign_in: SignIn, limits: FileLimits
) -> None:
    if not isinstance(transport, StdioServer):
        return
    if sign_in.kind == "none":
        if transport.token_env is not None:
            raise _Refused("server.token_env", "a server with no sign-in has no token")
        bench = (limits.bench_python, limits.bench_server)
        if transport.command[:2] != bench:
            raise _Refused(
                "server.sign_in.kind", "none is for the bench's servers only"
            )
    elif transport.token_env is None:
        raise _Refused("server.token_env", "is missing")


# Check 3: the sets and the rows.


def _rows(names: _SetNames, given: object, limits: FileLimits) -> tuple[MappedRow, ...]:
    tables = _tables(given if given is not None else [], "tool")
    if not tables:
        raise _Refused("the file", "it has no [[tool]]")
    rows: list[MappedRow] = []
    for place, table in enumerate(tables, 1):
        row = _row(names, place, table, limits)
        if any(found.model_name == row.model_name for found in rows):
            raise _Refused(f"tool {place}", f"the name of {row.model_name} is taken")
        rows.append(row)
    reads = {row.model_name for row in rows if row.action_class == "read"}
    for row in rows:
        look_up = None if row.sends is None else row.sends.look_up
        if look_up is not None and look_up.tool not in reads:
            where = f"tool {row.model_name.split(_JOINED_BY, 1)[1]}.sends.look_up"
            raise _Refused(where, "must be the name of a read of this file")
    return tuple(rows)


# What joins a connector's server to a tool's own name in the name the
# model knows the tool by.
_JOINED_BY = "__"


def _row(
    names: _SetNames, place: int, table: dict[str, Any], limits: FileLimits
) -> MappedRow:
    name = table.get("name")
    if (
        not isinstance(name, str)
        or _ROW_NAME.fullmatch(name) is None
        or _JOINED_BY in name
    ):
        raise _Refused(f"tool {place}.name", "must be a-z, 0-9 and _, with no __")
    model_name = f"{names.server}{_JOINED_BY}{name}"
    if len(model_name) > _MOST_MODEL_NAME:
        raise _Refused(f"tool {name}", f"{model_name} is over 64 characters")
    where = f"tool {name}"
    action_class = table.get("class")
    if action_class not in _CLASSES:
        raise _Refused(f"{where}.class", f"must be one of {', '.join(_CLASSES)}")
    fixed = _fixed(table.get("fixed", {}), f"{where}.fixed")
    drop = _names(table, "drop", where, 0, None)
    target = _names(table, "target", where, 0, 4)
    _apart(where, fixed, drop, target)
    most_items = _most_items(table, where)
    for name in most_items:
        if name in fixed or name in drop:
            raise _Refused(f"{where}.most_items", f"{name} is fixed or dropped")
    seen = _flag(table, "seen_by_others", where)
    cap = _whole(table, "output_cap", where, _LEAST_OUTPUT_CAP, limits.output_cap_chars)
    return MappedRow(
        model_name=model_name,
        server_tool=_server_tool(table, name, where),
        set_name=_set_of(names, table, where),
        action_class=cast(ActionClass, action_class),
        seen_by_others=True if seen is None else seen,
        fixed=fixed,
        drop=drop,
        output_cap=limits.output_cap_chars if cap is None else cap,
        target=target,
        most_items=most_items,
        undo=_undo_of(table, cast(ActionClass, action_class), where),
        named_by=_named_by(table, target, where),
        sends=_sends_of(names, table, target, where),
        sheet_into=_sheet_into(table, cast(ActionClass, action_class), where),
    )


def _sheet_into(
    table: dict[str, Any], action_class: ActionClass, where: str
) -> str | None:
    into = table.get("sheet_into")
    if into is None:
        return None
    if not isinstance(into, str) or not into:
        raise _Refused(f"{where}.sheet_into", "must be an argument's name")
    if action_class == "read":
        # Reads run several at a time, and no file is made for them.
        raise _Refused(f"{where}.sheet_into", "a read attaches no sheet")
    return into


def _named_by(table: dict[str, Any], target: tuple[str, ...], where: str) -> str | None:
    if "named_by" not in table:
        return None
    if not _is_tool_name(table["named_by"]):
        raise _Refused(f"{where}.named_by", "must be a tool's name")
    if len(target) != 1:
        raise _Refused(f"{where}.named_by", "needs a target of one argument")
    return cast(str, table["named_by"])


def _most_items(table: dict[str, Any], where: str) -> dict[str, int]:
    # A bound on a list argument, so that what one call makes is never more
    # than its undo can take back in one call. The approval keeps the
    # server's own bound where it is lower.
    given = _table(table.get("most_items", {}), f"{where}.most_items")
    for name, value in given.items():
        if not name or type(value) is not int or not 1 <= value <= _MOST_ITEMS:
            raise _Refused(
                f"{where}.most_items.{name}",
                f"must be a whole number from 1 to {_MOST_ITEMS}",
            )
    return cast(dict[str, int], given)


def _server_tool(table: dict[str, Any], name: str, where: str) -> str:
    server_tool = table.get("server_tool", name)
    if not _is_tool_name(server_tool):
        raise _Refused(f"{where}.server_tool", "must be a tool's name")
    return cast(str, server_tool)


def _is_tool_name(name: object) -> bool:
    return isinstance(name, str) and 1 <= len(name) <= 128 and name.isprintable()


def _set_of(names: _SetNames, table: dict[str, Any], where: str) -> str:
    name = table.get("set", names.service)
    if not isinstance(name, str) or _SET_NAME.fullmatch(name) is None:
        raise _Refused(f"{where}.set", "must be the name of a set")
    return names.full(name)


def _apart(
    where: str, fixed: JsonObject, drop: tuple[str, ...], target: tuple[str, ...]
) -> None:
    for name in drop:
        if name in fixed:
            raise _Refused(where, f"{name} is both fixed and dropped")
    for name in target:
        if name in fixed or name in drop:
            raise _Refused(f"{where}.target", f"{name} is fixed or dropped")


def _sends_of(
    names: _SetNames, table: dict[str, Any], target: tuple[str, ...], where: str
) -> SendRule | None:
    if "sends" not in table:
        return None
    where = f"{where}.sends"
    if table.get("class") == "read":
        raise _Refused(where, "a read sends nothing")
    given = _table(table["sends"], where)
    texts = _names(given, "texts", where, 1, 4)
    if not texts:
        raise _Refused(f"{where}.texts", "must name what is said there")
    if target != (given.get("to"),):
        # What the rules read as the call's target is then the place itself.
        raise _Refused(f"{where}.to", "must be the tool's one target")
    return SendRule(target[0], texts, _look_up_of(names, given, where))


def _look_up_of(names: _SetNames, given: dict[str, Any], where: str) -> LookUp | None:
    if not _LOOK_UP_KEYS & set(given):
        return None
    for key in sorted(_LOOK_UP_KEYS):
        value = given.get(key)
        if not isinstance(value, str) or not value or not value.isprintable():
            raise _Refused(f"{where}.{key}", "must be a text on a line")
    return LookUp(
        f"{names.server}{_JOINED_BY}{given['look_up']}",
        given["query"],
        given["name_line"],
        given["place_line"],
    )


def _undo_of(
    table: dict[str, Any], action_class: ActionClass, where: str
) -> UndoRule | None:
    if "undo" not in table:
        # Such a change runs without a question, since you can undo it.
        if action_class == "compensable":
            raise _Refused(f"{where}.undo", "is needed for class compensable")
        return None
    if action_class != "compensable":
        raise _Refused(f"{where}.undo", "is for class compensable only")
    return _undo(_table(table["undo"], f"{where}.undo"), f"{where}.undo")


def _undo(table: dict[str, Any], where: str) -> UndoRule:
    tool = table.get("tool")
    if not _is_tool_name(tool):
        raise _Refused(f"{where}.tool", "must be a tool's name")
    fixed = _fixed(table.get("fixed", {}), f"{where}.fixed")
    from_arguments = _text_table(table, "from_arguments", where)
    from_result = _text_table(table, "from_result", where)
    for name, pointer in from_result.items():
        if not _is_pointer(pointer):
            raise _Refused(f"{where}.from_result.{name}", "must be a JSON Pointer")
    items = _pointer_pairs(table, f"{where}.from_result_items")
    named = [*fixed, *from_arguments, *from_result, *items]
    if len(set(named)) != len(named):
        raise _Refused(where, "an argument is given two ways")
    note = table.get("note")
    if note is not None and not (isinstance(note, str) and 1 <= len(note) <= 200):
        raise _Refused(f"{where}.note", "must be a text of 1 to 200 characters")
    return UndoRule(cast(str, tool), fixed, from_arguments, from_result, items, note)


def _pointer_pairs(table: dict[str, Any], where: str) -> dict[str, tuple[str, str]]:
    # Each name maps to two pointers: the list's, and each item's value's.
    given = _table(table.get("from_result_items", {}), where)
    pairs: dict[str, tuple[str, str]] = {}
    for name, value in given.items():
        both = cast(list[object], value) if isinstance(value, list) else []
        if not (
            name
            and len(both) == 2
            and all(isinstance(each, str) and _is_pointer(each) for each in both)
        ):
            raise _Refused(f"{where}.{name}", "must be two JSON Pointers")
        pairs[name] = (cast(str, both[0]), cast(str, both[1]))
    return pairs


def _is_pointer(pointer: str) -> bool:
    # RFC 6901: empty for the whole value, else `/` before each step, and a
    # `~` only as `~0` or `~1`.
    if pointer == "":
        return True
    return pointer.startswith("/") and re.search(r"~(?![01])", pointer) is None


def _sets(
    names: _SetNames, given: object, rows: Sequence[MappedRow]
) -> tuple[ConnectorSet, ...]:
    declared: dict[str, str] = {}
    by_hand: set[str] = set()
    for place, table in enumerate(
        _tables(given if given is not None else [], "set"), 1
    ):
        name = table.get("name")
        if not isinstance(name, str) or _SET_NAME.fullmatch(name) is None:
            raise _Refused(f"set {place}.name", "must be a-z and 0-9, up to 16")
        full_name = names.full(name)
        if full_name in declared:
            raise _Refused(f"set {name}", "is named twice")
        about = table.get("about")
        if not isinstance(about, str) or not 1 <= len(about) <= 120:
            raise _Refused(f"set {name}.about", "must be a text of 1 to 120 characters")
        declared[full_name] = about
        if _flag(table, "by_hand", f"set {name}"):
            by_hand.add(full_name)
    used = {row.set_name for row in rows}
    for full_name in used - declared.keys():
        if full_name != names.server:
            raise _Refused("the file", f"no [[set]] is named for {full_name}")
        declared[full_name] = f"Tools of {names.server}."
    empty = sorted(declared.keys() - used)
    if empty:
        raise _Refused(f"set {empty[0]}", "no tool is in it")
    return tuple(
        ConnectorSet(name, declared[name], name in by_hand) for name in sorted(declared)
    )


# The shapes of values.


def _table(given: object, where: str) -> dict[str, Any]:
    if given is None:
        raise _Refused(where, "the table is missing")
    if not isinstance(given, dict):
        raise _Refused(where, "must be a table")
    return cast(dict[str, Any], given)


def _tables(given: object, where: str) -> list[dict[str, Any]]:
    if not isinstance(given, list):
        raise _Refused(where, f"must be written as [[{where}]] tables")
    if not all(isinstance(t, dict) for t in cast(list[object], given)):
        raise _Refused(where, f"must be written as [[{where}]] tables")
    return cast(list[dict[str, Any]], given)


def _refuse_keys(
    table: Mapping[str, Any], keys: frozenset[str] | set[str], where: str, why: str
) -> None:
    for key in sorted(keys):
        if key in table:
            raise _Refused(f"{where}.{key}", f"is {why}")


def _https(table: dict[str, Any], key: str, where: str) -> str:
    url = _optional_https(table, key, where)
    if url is None:
        raise _Refused(f"{where}.{key}", "is missing")
    return url


def _optional_https(table: dict[str, Any], key: str, where: str) -> str | None:
    url = table.get(key)
    if url is None:
        return None
    if not isinstance(url, str) or not _is_plain_https(url):
        raise _Refused(
            f"{where}.{key}", "must be an https URL with no user, query or fragment"
        )
    return url


def _is_plain_https(url: str) -> bool:
    if any(character <= " " or character == "\x7f" for character in url):
        return False
    try:
        parts = urlsplit(url)
    except ValueError:
        # Brackets that hold no IPv6 address, which urlsplit raises for.
        return False
    return (
        parts.scheme == "https"
        and bool(parts.hostname)
        and "@" not in parts.netloc
        and "?" not in url
        and "#" not in url
    )


def _texts(
    table: dict[str, Any], key: str, where: str, fewest: int, most: int | None
) -> tuple[str, ...] | None:
    given = table.get(key)
    if given is None:
        return None
    if not isinstance(given, list):
        raise _Refused(f"{where}.{key}", "must be a list of texts")
    texts = cast(list[object], given)
    if not all(isinstance(text, str) and text for text in texts):
        raise _Refused(f"{where}.{key}", "must be a list of texts")
    if len(texts) < fewest or (most is not None and len(texts) > most):
        limit = f"up to {most}" if most is not None else "any number"
        raise _Refused(f"{where}.{key}", f"must hold {fewest} to {limit}")
    return tuple(cast(list[str], texts))


def _names(
    table: dict[str, Any], key: str, where: str, fewest: int, most: int | None
) -> tuple[str, ...]:
    names = _texts(table, key, where, fewest, most) or ()
    if len(set(names)) != len(names):
        raise _Refused(f"{where}.{key}", "names an argument twice")
    return names


def _text_table(table: dict[str, Any], key: str, where: str) -> dict[str, str]:
    given = _table(table.get(key, {}), f"{where}.{key}")
    if not all(name and isinstance(value, str) for name, value in given.items()):
        raise _Refused(f"{where}.{key}", "must map names to texts")
    return cast(dict[str, str], given)


def _fixed(given: object, where: str) -> dict[str, JsonValue]:
    fixed = _table(given, where)
    for name, value in fixed.items():
        if not name or not _is_json(value):
            raise _Refused(f"{where}.{name}", "must be a value JSON can hold")
    return cast(dict[str, JsonValue], fixed)


def _is_json(value: object) -> bool:
    # TOML also has dates and times, which JSON has no form for.
    if isinstance(value, float):
        # TOML has nan and inf, and JSON has neither.
        return math.isfinite(value)
    if value is None or isinstance(value, (str, int, bool)):
        return True
    if isinstance(value, list):
        return all(_is_json(item) for item in cast(list[object], value))
    if isinstance(value, dict):
        return all(_is_json(item) for item in cast(dict[str, object], value).values())
    return False


def _flag(table: dict[str, Any], key: str, where: str) -> bool | None:
    value = table.get(key)
    if value is not None and not isinstance(value, bool):
        raise _Refused(f"{where}.{key}", "must be true or false")
    return value


def _whole(
    table: dict[str, Any], key: str, where: str, least: int, most: int
) -> int | None:
    value = table.get(key)
    if value is None:
        return None
    if type(value) is not int or not least <= value <= most:
        raise _Refused(
            f"{where}.{key}", f"must be a whole number from {least} to {most}"
        )
    return value


def connector_server(model_name: str) -> str | None:
    """Give the server of a connector tool by the name the model knows it by.

    None for a tool that is no connector's: a row's own name never holds the
    join, so the server is everything before its last one.
    """
    if _JOINED_BY not in model_name:
        return None
    return model_name.rsplit(_JOINED_BY, 1)[0]
