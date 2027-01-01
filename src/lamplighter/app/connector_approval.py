"""Checks a mapping file against the tools you approved, and reads the approved copy.

This is the fourth check of a mapping file. It runs at start against the
definitions in the approved copy, and at review against the server's
live tools, so a file is held to exactly the tools the model will see.
Each row's schema is narrowed here: shared definitions are written out
where they are used, the fixed and dropped arguments are taken out, and
no other argument is allowed.
"""

import copy
import hashlib
import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from lamplighter.app.connector_file import (
    FileLimits,
    MappedRow,
    MappingFile,
    mapping_path,
    read_mapping,
)
from lamplighter.app.json_depth import deeper_than
from lamplighter.app.schema_refs import inlined
from lamplighter.core import escaped, problems, unsupported
from lamplighter.core.attached_sheet import SHEET, asks_for_a_sheet
from lamplighter.ports import (
    HANDED_FILE_SCHEMA,
    ConnectorRow,
    ConnectorServer,
    JsonObject,
    SendRule,
    UndoRule,
    definition_hash,
    is_hash,
    saved_json,
)

_log = logging.getLogger(__name__)
_COPY_KEYS = frozenset(
    {
        "v",
        "server",
        "file_sha256",
        "approved_at",
        "revision",
        "file_text",
        "definitions",
        "hashes",
    }
)
# Tools' schemas nest a few levels. The bound keeps every walk of a schema,
# the narrowing's copy and the core's own check, inside Python's stack.
_MOST_SCHEMA_NESTING = 32


class _Refused(Exception):
    """The file does not fit the tools: where in the file, and what is wrong."""

    def __init__(self, where: str, what: str) -> None:
        super().__init__(f"{where}: {what}")


@dataclass(frozen=True, slots=True)
class ApprovedCopy:
    """What you said yes to at review, saved in the store.

    `file_text` is the mapping file, whose SHA-256 is `file_sha256`.
    `definitions` holds each server tool a row or an undo uses, as the
    server sent it, and `hashes` the `definition_hash` of each.
    """

    v: int
    server: str
    file_sha256: str
    approved_at: str
    revision: str
    file_text: str
    definitions: Mapping[str, JsonObject]
    hashes: Mapping[str, str]


def copy_path(store_dir: str, server: str) -> Path:
    """Give the place of a server's approved copy in the store."""
    return Path(store_dir) / "connectors" / f"{server}.approved.json"


def held_back_line(server: str) -> str:
    """Give the line that says a server waits for your review."""
    return (
        f"{server} is held back until you review it: lamplighter connectors review"
        f" {server}"
    )


def read_connector(
    own_dir: str, store_dir: str, server: str, limits: FileLimits
) -> ConnectorServer | str:
    """Read a server's mapping file and run all four checks, the last on its copy.

    Gives the server as the provider runs it, or the one line that leaves
    it out. A file with no copy, or one that changed since you approved
    it, holds its server back until you review it again.
    """
    text = mapping_path(own_dir, server).read_bytes()
    mapping = read_mapping(server, text, limits)
    if isinstance(mapping, str):
        return mapping
    path = copy_path(store_dir, server)
    found = read_copy(server, path.read_bytes()) if path.is_file() else None
    if found is None or found.file_sha256 != hashlib.sha256(text).hexdigest():
        return held_back_line(server)
    return approved(mapping, found.definitions)


def read_copy(server: str, text: bytes) -> ApprovedCopy | None:
    """Read a server's approved copy, or give None when it is not a whole one.

    A copy cut by a crash, edited by hand, or made for another server is
    not one you approved, so its server waits for a new review.
    """
    try:
        plain = json.loads(text.decode("utf-8"))
        # JSON's reader takes NaN, infinities and lone surrogates, which
        # no save or hash can hold.
        saved_json(plain)
    except (UnicodeDecodeError, ValueError, RecursionError):
        return None
    if not isinstance(plain, dict) or plain.keys() != _COPY_KEYS:
        return None
    found = _copy_of(cast(dict[str, Any], plain))
    if found is None or found.server != server:
        return None
    return found


def _copy_of(plain: dict[str, Any]) -> ApprovedCopy | None:
    texts = ("server", "file_sha256", "approved_at", "revision", "file_text")
    version = plain["v"]
    if (
        type(version) is not int
        or version != 1
        or not all(isinstance(plain[key], str) for key in texts)
    ):
        return None
    definitions, hashes = plain["definitions"], plain["hashes"]
    if not isinstance(definitions, dict) or not isinstance(hashes, dict):
        return None
    definitions = cast(dict[str, Any], definitions)
    if hashes.keys() != definitions.keys():
        return None
    for name, tool in definitions.items():
        if not isinstance(tool, dict):
            return None
        if hashes[name] != definition_hash(cast(JsonObject, tool)):
            return None
    file_text = cast(str, plain["file_text"])
    digest = hashlib.sha256(file_text.encode("utf-8")).hexdigest()
    if not is_hash(plain["file_sha256"]) or digest != plain["file_sha256"]:
        return None
    return ApprovedCopy(
        v=1,
        server=plain["server"],
        file_sha256=digest,
        approved_at=plain["approved_at"],
        revision=plain["revision"],
        file_text=file_text,
        definitions=cast(dict[str, JsonObject], definitions),
        hashes=cast(dict[str, str], hashes),
    )


def approved(
    mapping: MappingFile, definitions: Mapping[str, JsonObject]
) -> ConnectorServer | str:
    """Run the fourth check of a file against these definitions, by tool name.

    Gives the server as the provider runs it, or the one line that refuses
    the file. The definitions are the approved copy's at start, and the
    server's live tools at review.
    """
    try:
        rows = tuple(_row(mapping.server, row, definitions) for row in mapping.rows)
    except _Refused as refused:
        # The server's own names and keywords can be in the line, and it is
        # one line wherever it is shown.
        return escaped(f"connectors/{mapping.server}.toml: {refused}.")
    used = sorted(
        {row.server_tool for row in rows}
        | {row.undo.tool for row in rows if row.undo is not None}
        | {row.named_by for row in rows if row.named_by is not None}
    )
    return ConnectorServer(
        name=mapping.server,
        service=mapping.service,
        transport=mapping.transport,
        sign_in=mapping.sign_in,
        timeout_seconds=mapping.timeout_seconds,
        sets=mapping.sets,
        rows=rows,
        hashes={name: definition_hash(definitions[name]) for name in used},
        confirm=mapping.confirm,
    )


def _row(
    server: str, row: MappedRow, definitions: Mapping[str, JsonObject]
) -> ConnectorRow:
    where = f"tool {row.model_name.split('__', 1)[1]}"
    schema = _schema_of(row.server_tool, definitions, where)
    properties = _properties(schema)
    for name in (*row.drop, *row.fixed):
        if name not in properties:
            raise _Refused(where, f"{name} is not an argument of {row.server_tool}")
    for name in row.drop:
        if name in _required(schema):
            raise _Refused(
                f"{where}.drop", f"{name} is required, so it cannot be dropped"
            )
    _check_whole_rules(schema, (*row.drop, *row.fixed), where)
    _check_fixed(row.fixed, properties, f"{where}.fixed")
    narrowed = _narrowed(schema, (*row.drop, *row.fixed))
    narrowed = _naming_a_sheet(narrowed, row.sheet_into, f"{where}.sheet_into")
    _bound_lists(narrowed, row.most_items, f"{where}.most_items")
    unknown = unsupported(narrowed)
    if unknown:
        raise _Refused(where, f"the check cannot read {', '.join(unknown)}")
    for name in row.target:
        if name not in _properties(narrowed):
            raise _Refused(
                f"{where}.target", f"{name} is not an argument the model sends"
            )
    if row.undo is not None:
        sent = {*_properties(narrowed), *row.fixed}
        _check_undo(row.undo, sent, definitions, f"{where}.undo")
    if row.named_by is not None:
        _check_named_by(row.named_by, row.target, definitions, f"{where}.named_by")
    return ConnectorRow(
        model_name=row.model_name,
        server_tool=row.server_tool,
        set_name=row.set_name,
        action_class=row.action_class,
        seen_by_others=row.seen_by_others,
        fixed=row.fixed,
        arguments_schema=narrowed,
        description=_description(server, row.server_tool, definitions[row.server_tool]),
        output_cap=row.output_cap,
        target=row.target,
        undo=row.undo,
        named_by=row.named_by,
        sends=_sends(row, _properties(narrowed)),
        sheet_into=row.sheet_into,
    )


def _naming_a_sheet(schema: JsonObject, name: str | None, where: str) -> JsonObject:
    if name is None:
        return schema
    # Only a tool of this app's own takes a file by where it is kept, so no
    # server is ever sent one that it can't read.
    if _properties(schema).get(name) != HANDED_FILE_SCHEMA:
        raise _Refused(where, f"{name} does not hold a file that the app made")
    if name not in _required(schema):
        raise _Refused(where, f"{name} must be required")
    if SHEET in _properties(schema):
        raise _Refused(where, f"the tool has an argument {SHEET} of its own")
    return asks_for_a_sheet(schema, name)


def _sends(row: MappedRow, properties: Mapping[str, Any]) -> SendRule | None:
    # A service that renamed its argument leaves the tool as it was before a job
    # could send with it: each call asks. The account goes on working.
    if row.sends is None:
        return None
    gone = [name for name in row.sends.texts if name not in properties]
    if not gone:
        return row.sends
    _log.warning(
        "No job can send with %s by itself: it has no argument %s any more.",
        row.model_name,
        gone[0],
    )
    return None


def _schema_of(
    tool: str, definitions: Mapping[str, JsonObject], where: str
) -> JsonObject:
    definition = definitions.get(tool)
    if definition is None:
        raise _Refused(where, f"the server has no tool {tool}")
    schema = definition.get("inputSchema")
    if not isinstance(schema, dict) or schema.get("type") != "object":
        raise _Refused(where, f"{tool} has no object schema for its arguments")
    if deeper_than(schema, _MOST_SCHEMA_NESTING):
        raise _Refused(
            where, f"{tool}'s schema nests more than {_MOST_SCHEMA_NESTING} deep"
        )
    written = inlined(schema)
    if isinstance(written, str):
        raise _Refused(where, f"{tool}'s $defs cannot be written out: {written}")
    # Copies of shared definitions can nest deeper than the schema as sent.
    if deeper_than(written, _MOST_SCHEMA_NESTING):
        raise _Refused(
            where, f"{tool}'s schema nests more than {_MOST_SCHEMA_NESTING} deep"
        )
    schema = written
    # These two are read before the core's check sees the schema, so a
    # shape the check would refuse must not be read as empty first.
    if not isinstance(schema.get("properties", {}), dict):
        raise _Refused(where, f"{tool}'s properties are not an object")
    required = schema.get("required", [])
    if not isinstance(required, list) or not all(
        isinstance(name, str) for name in cast(list[object], required)
    ):
        raise _Refused(where, f"{tool}'s required is not a list of names")
    return schema


def _properties(schema: JsonObject) -> Mapping[str, Any]:
    # `_schema_of` has made sure `properties`, when there, is an object.
    return cast(Mapping[str, Any], schema.get("properties", {}))


def _required(schema: JsonObject) -> tuple[str, ...]:
    # `_schema_of` has made sure `required`, when there, is a list of names.
    return tuple(cast(list[str], schema.get("required", [])))


def _check_whole_rules(
    schema: JsonObject, removed: tuple[str, ...], where: str
) -> None:
    # A top-level `anyOf`, `propertyNames` or `enum` is a rule over all
    # the arguments at once. The model's arguments are checked without the
    # fixed and dropped ones, and the fixed values one at a time, so no
    # check would see the call that is sent against such a rule.
    if not removed:
        return
    for keyword in ("anyOf", "propertyNames", "enum"):
        if keyword in schema:
            raise _Refused(
                where,
                f"the check cannot read the top level's {keyword} without"
                f" {', '.join(removed)}",
            )


def _check_fixed(fixed: JsonObject, properties: Mapping[str, Any], where: str) -> None:
    # Each value is held to exactly the check the model's would be: the
    # core's own, on a schema of that one argument.
    for name, value in fixed.items():
        alone: JsonObject = {
            "type": "object",
            "properties": {name: properties[name]},
            "required": [name],
        }
        unknown = unsupported(alone)
        if unknown:
            raise _Refused(
                f"{where}.{name}", f"the check cannot read {', '.join(unknown)}"
            )
        found = problems(alone, {name: value})
        if found:
            raise _Refused(f"{where}.{name}", found[0].removeprefix(f"{name}: "))


def _bound_lists(
    narrowed: JsonObject, most_items: Mapping[str, int], where: str
) -> None:
    # The file's bound holds unless the server's own is already lower. A
    # server's bound that is not a whole number is left for the check to
    # refuse, never written over.
    properties = cast(dict[str, Any], narrowed["properties"])
    for name, most in most_items.items():
        inner = properties.get(name)
        if not isinstance(inner, dict) or not _is_list(cast(JsonObject, inner)):
            raise _Refused(f"{where}.{name}", "is not a list the model sends")
        bounded = dict(cast(JsonObject, inner))
        own = bounded.get("maxItems", most)
        if type(own) is int:
            bounded["maxItems"] = min(own, most)
        properties[name] = bounded


def _is_list(schema: JsonObject) -> bool:
    return schema.get("type") == "array"


def _narrowed(schema: JsonObject, removed: tuple[str, ...]) -> JsonObject:
    narrowed = cast(dict[str, Any], copy.deepcopy(dict(schema)))
    properties = dict(_properties(narrowed))
    for name in removed:
        properties.pop(name, None)
    narrowed["properties"] = properties
    if "required" in narrowed:
        narrowed["required"] = [n for n in _required(narrowed) if n not in removed]
    narrowed["additionalProperties"] = False
    return narrowed


def _check_undo(
    undo: UndoRule,
    sent: set[str],
    definitions: Mapping[str, JsonObject],
    where: str,
) -> None:
    schema = _schema_of(undo.tool, definitions, where)
    properties = _properties(schema)
    given = {
        *undo.fixed,
        *undo.from_arguments,
        *undo.from_result,
        *undo.from_result_items,
    }
    for name in sorted(given):
        if name not in properties:
            raise _Refused(where, f"{name} is not an argument of {undo.tool}")
    for name in _required(schema):
        if name not in given:
            raise _Refused(where, f"nothing gives {undo.tool} its {name}")
    for name in sorted(undo.from_result_items):
        inner = properties[name]
        if not isinstance(inner, dict) or not _is_list(cast(JsonObject, inner)):
            raise _Refused(
                f"{where}.from_result_items.{name}", f"{undo.tool} takes no list there"
            )
    for name, original in undo.from_arguments.items():
        if original not in sent:
            raise _Refused(
                f"{where}.from_arguments.{name}", f"no call sends {original}"
            )
    _check_fixed(undo.fixed, properties, f"{where}.fixed")


def _check_named_by(
    tool: str,
    target: tuple[str, ...],
    definitions: Mapping[str, JsonObject],
    where: str,
) -> None:
    # It is sent the target alone, under the name the row's own call gives it.
    schema = _schema_of(tool, definitions, where)
    if target[0] not in _properties(schema):
        raise _Refused(where, f"{target[0]} is not an argument of {tool}")
    for name in _required(schema):
        if name not in target:
            raise _Refused(where, f"nothing gives {tool} its {name}")


def _description(server: str, tool: str, definition: JsonObject) -> str:
    for key in ("description", "title"):
        text = definition.get(key)
        if isinstance(text, str) and text.strip():
            return text
    return f"Tool {tool} of {server}."
