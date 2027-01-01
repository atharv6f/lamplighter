"""The records of a connector server, as its mapping file and your review give them.

The app reads each mapping file into these records, and the MCP provider
reads only the records, never a file. All of them are plain values.
"""

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, cast

from lamplighter.ports.effect_ledger import ActionClass
from lamplighter.ports.json_text import saved_json
from lamplighter.ports.json_value import JsonObject

# The parts of a tool's definition that a model or a check reads. `_meta`
# and `icons` are left out, so a change to them does not hold a server back.
_HASHED = ("name", "title", "description", "inputSchema", "outputSchema", "annotations")


@dataclass(frozen=True, slots=True)
class StdioServer:
    """A server run as a program on this Mac.

    `command` is its program and arguments, never one shell line, and
    `command_sha256` the hash its program must have before each start.
    `token_env` names the variable it reads its token from, and is None
    when it has no sign-in. `env` holds the file's other variables.
    """

    kind: Literal["stdio"]
    command: tuple[str, ...]
    command_sha256: str
    token_env: str | None
    env: Mapping[str, str]


@dataclass(frozen=True, slots=True)
class HttpServer:
    """A server reached over HTTP, at one `https` address."""

    kind: Literal["http"]
    url: str


type ServerTransport = StdioServer | HttpServer


@dataclass(frozen=True, slots=True)
class OAuthSignIn:
    """A sign-in through OAuth, with every address pinned by your file.

    The broker takes none of these from a server or a service, so neither
    can send your sign-in somewhere else. `resource` is the server's URL.
    """

    kind: Literal["oauth"]
    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    revocation_endpoint: str | None
    registration_endpoint: str | None
    resource: str
    scopes: tuple[str, ...]
    client: Literal["typed", "dynamic"]
    client_secret: bool
    redirect_port: int
    redirect_host: Literal["127.0.0.1", "localhost"]
    extra_authorization: Mapping[str, str]


@dataclass(frozen=True, slots=True)
class StaticSignIn:
    """A token you type at sign-in."""

    kind: Literal["static"]


@dataclass(frozen=True, slots=True)
class NoSignIn:
    """No sign-in, which only the bench's made-up servers may have."""

    kind: Literal["none"]


type SignIn = OAuthSignIn | StaticSignIn | NoSignIn


@dataclass(frozen=True, slots=True)
class SignedInAs:
    """Who signed in to a service, as the service itself says.

    `key` never changes and is what two sign-ins are compared by. It is None
    where a service was asked later and gave the address alone. `shown`
    is what you know the account by, such as its address, and may change.
    `company` says that an organization runs the account.
    """

    key: str | None
    shown: str
    company: bool


def same_person(one: SignedInAs, other: SignedInAs) -> bool:
    """Say whether two sign-ins are of one account, by its key where both have it."""
    if one.key is None or other.key is None:
        return one.shown.casefold() == other.shown.casefold()
    return one.key == other.key


def signed_in_as(plain: object) -> SignedInAs | None:
    """Read who signed in from its saved form, or None for anything else."""
    if not isinstance(plain, dict):
        return None
    table = cast(dict[str, object], plain)
    key, shown, company = (table.get(name) for name in ("key", "shown", "company"))
    if table.keys() != {"key", "shown", "company"} or not isinstance(company, bool):
        return None
    if key == "" or not isinstance(key, str | None):
        return None
    if not isinstance(shown, str) or not shown:
        return None
    return SignedInAs(key, shown, company)


@dataclass(frozen=True, slots=True)
class UndoRule:
    """How a row's change is put back: one call of another of the server's tools.

    The undo call's arguments are its `fixed` values, the values of the
    original call's arguments named by `from_arguments`, the values a JSON
    Pointer of `from_result` finds in the original call's structured
    result, and the lists `from_result_items` gathers there. Each of those
    is two pointers: one finds a list in the result, and the other finds a
    value in each of its items. The structured result is the result's
    `structuredContent`, or, when it has none, the JSON object of its one
    text block. `note` is your words for what the undo does beyond the call.
    """

    tool: str
    fixed: JsonObject
    from_arguments: Mapping[str, str]
    from_result: Mapping[str, str]
    from_result_items: Mapping[str, tuple[str, str]]
    note: str | None


@dataclass(frozen=True, slots=True)
class ConfirmRule:
    """How your yes answers a server that asks you to confirm a call.

    A server may answer a call with a form of one choice, asking whether
    you allow it. `field` is the form's one field, and `yes` the value your
    yes sends in it. A no sends nothing.
    """

    field: str
    yes: str


@dataclass(frozen=True, slots=True)
class LookUp:
    """How a service is asked for a place by its name.

    `tool` is the model name of the read that finds it, given the name as `query`.
    In its answer, a line that starts with `name_line` holds the name of a place,
    and the next one that starts with `place_line` the place itself.
    """

    tool: str
    query: str
    name_line: str
    place_line: str


@dataclass(frozen=True, slots=True)
class SendRule:
    """How a row's change can go to one agreed place with nobody looking first.

    `to` names the argument that is the place, and `texts` those that are what is
    said there. A call that gives any other isn't one of these. `look_up` is None
    where the place is an email address: it has no other name to ask for, and you
    agree to it as it stands.
    """

    to: str
    texts: tuple[str, ...]
    look_up: LookUp | None


@dataclass(frozen=True, slots=True)
class ConnectorSet:
    """A set of a server's tools, which a run loads whole: its full name and about.

    The tools of one that is `by_hand` are for what you press in the app. No
    chat or job is given them.
    """

    full_name: str
    about: str
    by_hand: bool = False


@dataclass(frozen=True, slots=True)
class ConnectorRow:
    """One tool of a server, as the model sees it: a row of your mapping file.

    `model_name` is `<server>__<row>`. `arguments_schema` is the server's
    schema with its `$defs` written out where they are used, the `fixed`
    names and the dropped ones taken out, and no other arguments allowed,
    and `description` is the approved one. The class and `seen_by_others`
    are yours. `target` names the arguments whose values say what a call
    touches. `named_by` is the server's tool that tells what the one target
    is called, for a target that is an id no person can read. `sends` says how
    a job may send with it by itself, or None. `sheet_into` is the server's
    argument that holds a file: its schema here asks for a sheet's id instead, and
    code makes the file.
    """

    model_name: str
    server_tool: str
    set_name: str
    action_class: ActionClass
    seen_by_others: bool
    fixed: JsonObject
    arguments_schema: JsonObject
    description: str
    output_cap: int
    target: tuple[str, ...]
    undo: UndoRule | None
    named_by: str | None = None
    sends: SendRule | None = None
    sheet_into: str | None = None


@dataclass(frozen=True, slots=True)
class ConnectorServer:
    """One server whose file passed its checks against the copy you approved.

    `name` is the id of one account, and `service` the app it is an account of.
    `timeout_seconds` is the most one call may take. `hashes` holds the
    hash of each approved definition by its tool's name, which the live
    tools must still have. `confirm` says how your yes answers the server
    when it asks you to confirm a call, and is None when it may not ask.
    """

    name: str
    service: str
    transport: ServerTransport
    sign_in: SignIn
    timeout_seconds: int
    sets: tuple[ConnectorSet, ...]
    rows: tuple[ConnectorRow, ...]
    hashes: Mapping[str, str]
    confirm: ConfirmRule | None


def definition_hash(tool: JsonObject) -> str:
    """Give the SHA-256 of the parts of a tool's definition that are read.

    Keys are sorted before hashing, so their order changes nothing.
    """
    kept = {key: tool[key] for key in _HASHED if key in tool}
    return hashlib.sha256(saved_json(kept).encode("utf-8")).hexdigest()
