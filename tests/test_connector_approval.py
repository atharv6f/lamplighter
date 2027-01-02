"""The fourth check of a mapping file, against the tools you approved, and the copy."""

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from lamplighter.app.connector_approval import (
    ApprovedCopy,
    approved,
    copy_path,
    held_back_line,
    read_connector,
    read_copy,
)
from lamplighter.app.connector_file import MappingFile, mapping_path, read_mapping
from lamplighter.ports import (
    HANDED_FILE_SCHEMA,
    ConnectorRow,
    ConnectorServer,
    JsonObject,
    definition_hash,
)
from tests.test_connector_file import HTTP_FILE, SENDS, SHEET_INTO, limits

LIST_NOTES: dict[str, Any] = {
    "name": "list_notes",
    "description": "List the made-up notes.",
    "inputSchema": {
        "type": "object",
        "properties": {"limit": {"type": "integer", "minimum": 1}},
    },
    "_meta": {"made-up": True},
}
CREATE_NOTE: dict[str, Any] = {
    "name": "create_note",
    "title": "Create a note",
    "inputSchema": {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Its title."},
            "folder": {"type": "string", "enum": ["inbox", "archive"]},
            "share_with": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["title", "folder"],
    },
    "annotations": {"destructiveHint": False},
}
DELETE_NOTE: dict[str, Any] = {
    "name": "delete_note",
    "inputSchema": {
        "type": "object",
        "properties": {"id": {"type": "string"}},
        "required": ["id"],
    },
}
BOARD_NAME: dict[str, Any] = {
    "name": "board_name",
    "description": "Give a board's name.",
    "inputSchema": {
        "type": "object",
        "properties": {"title": {"type": "string"}, "short": {"type": "boolean"}},
        "required": ["title"],
    },
}
NAMED_FILE = HTTP_FILE.replace(
    'target = ["title"]', 'target = ["title"]\nnamed_by = "board_name"'
)
TOOLS = {tool["name"]: tool for tool in (LIST_NOTES, CREATE_NOTE, DELETE_NOTE)}


def mapping(tmp_path: Path, text: str = HTTP_FILE) -> MappingFile:
    found = read_mapping("notes", text.encode(), limits(tmp_path))
    assert isinstance(found, MappingFile), found
    return found


def test_a_file_that_fits_its_tools_gives_the_rows_the_model_sees(
    tmp_path: Path,
) -> None:
    found = approved(mapping(tmp_path), TOOLS)
    assert isinstance(found, ConnectorServer), found
    assert found.rows == (
        ConnectorRow(
            model_name="notes__list_notes",
            server_tool="list_notes",
            set_name="notes",
            action_class="read",
            seen_by_others=False,
            fixed={},
            arguments_schema={
                "type": "object",
                "properties": {"limit": {"type": "integer", "minimum": 1}},
                "additionalProperties": False,
            },
            description="List the made-up notes.",
            output_cap=30_000,
            target=(),
            undo=None,
        ),
        ConnectorRow(
            model_name="notes__add_note",
            server_tool="create_note",
            set_name="notes",
            action_class="compensable",
            seen_by_others=True,
            fixed={"folder": "inbox"},
            arguments_schema={
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Its title."}
                },
                "required": ["title"],
                "additionalProperties": False,
            },
            description="Create a note",
            output_cap=2_000,
            target=("title",),
            undo=found.rows[1].undo,
        ),
    )
    assert found.hashes == {name: definition_hash(tool) for name, tool in TOOLS.items()}
    # The tools themselves are left as the server sent them.
    assert "additionalProperties" not in CREATE_NOTE["inputSchema"]


def test_a_tool_with_no_words_is_named_by_its_server() -> None:
    tools = {**TOOLS, "list_notes": {**LIST_NOTES, "description": "  "}}
    text = HTTP_FILE
    found = approved(mapping(Path("/"), text), tools)
    assert isinstance(found, ConnectorServer)
    assert found.rows[0].description == "Tool list_notes of notes."


def without(tool: dict[str, Any], name: str) -> dict[str, Any]:
    schema = tool["inputSchema"]
    return {
        **tool,
        "inputSchema": {
            **schema,
            "properties": {k: v for k, v in schema["properties"].items() if k != name},
        },
    }


def with_property(tool: dict[str, Any], name: str, value: object) -> dict[str, Any]:
    schema = tool["inputSchema"]
    return {
        **tool,
        "inputSchema": {**schema, "properties": {**schema["properties"], name: value}},
    }


def nested_schema(levels: int) -> dict[str, Any]:
    # Each level is an array schema whose items are the next level.
    schema: dict[str, Any] = {"type": "string"}
    for _ in range(levels):
        schema = {"type": "array", "items": schema}
    return schema


@pytest.mark.parametrize(
    ("tools", "line"),
    [
        (
            {k: v for k, v in TOOLS.items() if k != "create_note"},
            "tool add_note: the server has no tool create_note",
        ),
        (
            {k: v for k, v in TOOLS.items() if k != "delete_note"},
            "tool add_note.undo: the server has no tool delete_note",
        ),
        (
            {**TOOLS, "list_notes": {**LIST_NOTES, "inputSchema": {"type": "array"}}},
            "tool list_notes: list_notes has no object schema for its arguments",
        ),
        (
            {**TOOLS, "create_note": without(CREATE_NOTE, "share_with")},
            "tool add_note: share_with is not an argument of create_note",
        ),
        (
            {
                **TOOLS,
                "create_note": {
                    **CREATE_NOTE,
                    "inputSchema": {
                        **CREATE_NOTE["inputSchema"],
                        "required": ["title", "folder", "share_with"],
                    },
                },
            },
            "tool add_note.drop: share_with is required, so it cannot be dropped",
        ),
        (
            {
                **TOOLS,
                "create_note": with_property(
                    CREATE_NOTE, "folder", {"type": "string", "enum": ["archive"]}
                ),
            },
            'tool add_note.fixed.folder: must be one of "archive"',
        ),
        (
            {
                **TOOLS,
                "create_note": with_property(
                    CREATE_NOTE, "folder", {"type": "string", "pattern": "^a"}
                ),
            },
            "tool add_note.fixed.folder: the check cannot read folder.pattern",
        ),
        (
            {
                **TOOLS,
                "create_note": with_property(
                    CREATE_NOTE, "title", {"type": "string", "pattern": "^a"}
                ),
            },
            "tool add_note: the check cannot read title.pattern",
        ),
        (
            {**TOOLS, "create_note": without(CREATE_NOTE, "title")},
            "tool add_note.target: title is not an argument the model sends",
        ),
        (
            {
                **TOOLS,
                "delete_note": {
                    **DELETE_NOTE,
                    "inputSchema": {
                        "type": "object",
                        "properties": {"id": {"type": "string"}, "why": {}},
                        "required": ["id", "why"],
                    },
                },
            },
            "tool add_note.undo: nothing gives delete_note its why",
        ),
        (
            {**TOOLS, "delete_note": without(DELETE_NOTE, "id")},
            "tool add_note.undo: id is not an argument of delete_note",
        ),
        (
            {
                **TOOLS,
                "create_note": {
                    **CREATE_NOTE,
                    "inputSchema": {**CREATE_NOTE["inputSchema"], "properties": []},
                },
            },
            "tool add_note: create_note's properties are not an object",
        ),
        (
            {
                **TOOLS,
                "create_note": {
                    **CREATE_NOTE,
                    "inputSchema": {
                        **CREATE_NOTE["inputSchema"],
                        "required": "share_with",
                    },
                },
            },
            "tool add_note: create_note's required is not a list of names",
        ),
        (
            {
                **TOOLS,
                "list_notes": {
                    **LIST_NOTES,
                    "inputSchema": {
                        "type": "object",
                        "properties": {"limit": nested_schema(30)},
                    },
                },
            },
            "tool list_notes: list_notes's schema nests more than 32 deep",
        ),
        (
            {
                **TOOLS,
                "create_note": with_property(
                    CREATE_NOTE, "title", {"type": "string", "made\nup": 1}
                ),
            },
            "tool add_note: the check cannot read title.made\\nup",
        ),
    ],
    ids=[
        "no such tool",
        "no such undo tool",
        "not an object schema",
        "a dropped name that is not there",
        "a required name dropped",
        "a fixed value that does not fit",
        "a fixed value's rule the check cannot read",
        "a narrowed schema the check cannot read",
        "a target the model does not send",
        "an undo argument nothing gives",
        "an undo argument the tool lacks",
        "properties that are not an object",
        "a required that is not a list",
        "a schema nested past the bound",
        "a keyword with a line break",
    ],
)
def test_a_file_that_does_not_fit_its_tools_is_refused_with_one_line(
    tmp_path: Path, tools: dict[str, Any], line: str
) -> None:
    assert approved(mapping(tmp_path), tools) == f"connectors/notes.toml: {line}."


def test_a_schema_nested_to_the_bound_is_read() -> None:
    # The schema is 1 deep and `properties` 2. Then `limit` is 29 array
    # schemas, each the `items` of the one before, around a string schema:
    # 30 more, so 32 in all.
    tools = {
        **TOOLS,
        "list_notes": {
            **LIST_NOTES,
            "inputSchema": {
                "type": "object",
                "properties": {"limit": nested_schema(29)},
            },
        },
    }
    assert isinstance(approved(mapping(Path("/"), HTTP_FILE), tools), ConnectorServer)


# A made-up tool written the way Google's servers write theirs: shared
# definitions under `$defs`, pointed to with `$ref`, and notes the check
# passes over.
SHARED_PARTS: dict[str, Any] = {
    **CREATE_NOTE,
    "inputSchema": {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Its title."},
            "folder": {"$ref": "#/$defs/Folder", "description": "Where it goes."},
            "share_with": {"type": "array", "items": {"$ref": "#/$defs/Person"}},
            "size": {"type": "integer", "format": "int32", "readOnly": True},
        },
        "required": ["title", "folder"],
        "$defs": {
            "Folder": {
                "type": "string",
                "description": "A folder.",
                "enum": ["inbox", "archive"],
                "x-google-enum-descriptions": ["New notes.", "Old notes."],
            },
            "Person": {"type": "string", "format": "byte"},
        },
    },
}


def test_shared_parts_are_written_out_where_they_are_used(tmp_path: Path) -> None:
    found = approved(mapping(tmp_path), {**TOOLS, "create_note": SHARED_PARTS})
    assert isinstance(found, ConnectorServer), found
    assert found.rows[1].arguments_schema == {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Its title."},
            "size": {"type": "integer", "format": "int32", "readOnly": True},
        },
        "required": ["title"],
        "additionalProperties": False,
    }
    # The fixed folder was held to the written-out enum: a value outside
    # it is refused.
    text = HTTP_FILE.replace('folder = "inbox"', 'folder = "made-up"')
    refused = approved(mapping(tmp_path, text), {**TOOLS, "create_note": SHARED_PARTS})
    assert refused == (
        'connectors/notes.toml: tool add_note.fixed.folder: must be one of "inbox",'
        ' "archive".'
    )
    # The hash is of the tool as the server sent it.
    assert found.hashes["create_note"] == definition_hash(SHARED_PARTS)


@pytest.mark.parametrize(
    ("pointer", "line"),
    [
        (
            "#/$defs/Nobody",
            "tool add_note: create_note's $defs cannot be written out:"
            " share_with.items.$ref as written",
        ),
        (
            "#/$defs/Group",
            "tool add_note: create_note's $defs cannot be written out:"
            " $defs.Group refers to itself",
        ),
    ],
)
def test_a_pointer_that_cannot_be_written_out_is_refused(
    tmp_path: Path, pointer: str, line: str
) -> None:
    schema = SHARED_PARTS["inputSchema"]
    defs = {
        **schema["$defs"],
        "Group": {"type": "object", "properties": {"in": {"$ref": "#/$defs/Group"}}},
    }
    items = {"$ref": pointer}
    tool = {
        **SHARED_PARTS,
        "inputSchema": {
            **schema,
            "properties": {
                **schema["properties"],
                "share_with": {"type": "array", "items": items},
            },
            "$defs": defs,
        },
    }
    found = approved(mapping(tmp_path), {**TOOLS, "create_note": tool})
    assert found == f"connectors/notes.toml: {line}."


def test_shared_parts_that_nest_past_the_bound_once_written_out_are_refused(
    tmp_path: Path,
) -> None:
    # Sent, the pointer is 4 deep and the definition reaches 32, so the
    # tool is within the bound; written out, the definition starts at the
    # pointer's place and reaches 33.
    tools = {
        **TOOLS,
        "list_notes": {
            **LIST_NOTES,
            "inputSchema": {
                "type": "object",
                "properties": {
                    "limit": {"type": "array", "items": {"$ref": "#/$defs/Deep"}}
                },
                "$defs": {"Deep": nested_schema(29)},
            },
        },
    }
    assert approved(mapping(tmp_path), tools) == (
        "connectors/notes.toml: tool list_notes: list_notes's schema nests more"
        " than 32 deep."
    )


def test_an_undo_s_fixed_value_is_held_to_the_undo_tool_s_schema(
    tmp_path: Path,
) -> None:
    text = HTTP_FILE.replace(
        'from_result = { id = "/id" }',
        'from_result = { id = "/id" }, fixed = { hard = "yes" }',
    )
    tools = {
        **TOOLS,
        "delete_note": with_property(DELETE_NOTE, "hard", {"type": "boolean"}),
    }
    assert approved(mapping(tmp_path, text), tools) == (
        "connectors/notes.toml: tool add_note.undo.fixed.hard: must be a boolean,"
        " not a string."
    )
    fits = text.replace('hard = "yes"', "hard = true")
    assert isinstance(approved(mapping(tmp_path, fits), tools), ConnectorServer)


def test_an_undo_takes_only_what_the_call_sends(tmp_path: Path) -> None:
    text = HTTP_FILE.replace(
        'from_result = { id = "/id" }',
        'from_result = { id = "/id" }, from_arguments = { why = "share_with" }',
    )
    tools = {**TOOLS, "delete_note": with_property(DELETE_NOTE, "why", {})}
    assert approved(mapping(tmp_path, text), tools) == (
        "connectors/notes.toml: tool add_note.undo.from_arguments.why: no call sends"
        " share_with."
    )
    sends = text.replace('why = "share_with"', 'why = "folder"')
    assert isinstance(approved(mapping(tmp_path, sends), tools), ConnectorServer)


def copy_text(**changes: Any) -> bytes:
    file_text = HTTP_FILE
    plain: dict[str, Any] = {
        "v": 1,
        "server": "notes",
        "file_sha256": hashlib.sha256(file_text.encode()).hexdigest(),
        "approved_at": "2026-11-29T09:14:00Z",
        "revision": "2025-11-25",
        "file_text": file_text,
        "definitions": TOOLS,
        "hashes": {name: definition_hash(tool) for name, tool in TOOLS.items()},
    }
    plain.update(changes)
    return json.dumps(plain).encode()


def test_a_whole_copy_is_read_back() -> None:
    found = read_copy("notes", copy_text())
    assert isinstance(found, ApprovedCopy)
    assert found.definitions == TOOLS
    assert found.file_text == HTTP_FILE


@pytest.mark.parametrize(
    "text",
    [
        copy_text()[:-10],
        b"\xff",
        b"[" * 100_000,
        copy_text(v=2),
        copy_text(server="other"),
        copy_text(extra=1),
        copy_text(file_sha256="0" * 64),
        copy_text(
            hashes={
                **{n: definition_hash(t) for n, t in TOOLS.items()},
                "list_notes": "0" * 64,
            }
        ),
        copy_text(hashes={"list_notes": definition_hash(LIST_NOTES)}),
        copy_text(
            hashes={**{n: definition_hash(t) for n, t in TOOLS.items()}, "x": "0" * 64}
        ),
        # The hash a list would get, so only the shape check refuses it.
        copy_text(
            definitions={**TOOLS, "list_notes": [1]},
            hashes={
                **{n: definition_hash(t) for n, t in TOOLS.items()},
                "list_notes": definition_hash({}),
            },
        ),
        copy_text(revision=7),
        copy_text(v=True),
        copy_text(v=1.0),
        copy_text().replace(b'"minimum": 1', b'"minimum": NaN'),
        copy_text().replace(b'"minimum": 1', b'"minimum": 1e400'),
        copy_text().replace(b'"Its title."', b'"Its \\ud800title."'),
    ],
    ids=[
        "cut",
        "not text",
        "too deep",
        "another version",
        "another server",
        "a key it does not have",
        "a file hash that is not its text's",
        "a definition hash that is not its definition's",
        "hashes missing for some tools",
        "a hash for a tool it does not hold",
        "a definition that is not an object",
        "a revision that is not a text",
        "a version that is true",
        "a version that is a float",
        "a NaN",
        "a number too large for a float",
        "a lone surrogate",
    ],
)
def test_a_copy_that_is_not_whole_is_none(text: bytes) -> None:
    assert read_copy("notes", text) is None


def place(tmp_path: Path, file_text: str, copy: bytes | None) -> tuple[str, str]:
    own, store = tmp_path / "own", tmp_path / "store"
    mapping_path(str(own), "notes").parent.mkdir(parents=True)
    mapping_path(str(own), "notes").write_text(file_text)
    copy_path(str(store), "notes").parent.mkdir(parents=True)
    if copy is not None:
        copy_path(str(store), "notes").write_bytes(copy)
    return str(own), str(store)


def test_a_server_whose_file_matches_its_copy_is_read_whole(tmp_path: Path) -> None:
    own, store = place(tmp_path, HTTP_FILE, copy_text())
    found = read_connector(own, store, "notes", limits(tmp_path))
    assert found == approved(mapping(tmp_path), TOOLS)


@pytest.mark.parametrize("copy", [None, b"{}"], ids=["no copy", "a broken copy"])
def test_a_server_with_no_whole_copy_is_held_back(
    tmp_path: Path, copy: bytes | None
) -> None:
    own, store = place(tmp_path, HTTP_FILE, copy)
    assert read_connector(own, store, "notes", limits(tmp_path)) == held_back_line(
        "notes"
    )


def test_a_file_changed_since_its_review_is_held_back(tmp_path: Path) -> None:
    edited = HTTP_FILE.replace("seen_by_others = false", "seen_by_others = true")
    own, store = place(tmp_path, edited, copy_text())
    assert read_connector(own, store, "notes", limits(tmp_path)) == (
        "notes is held back until you review it in the app, under Connections, or with"
        " lamplighter connectors review notes"
    )


def test_a_file_that_fails_its_first_checks_says_so_before_its_copy(
    tmp_path: Path,
) -> None:
    own, store = place(tmp_path, HTTP_FILE.replace("v = 1", "v = 2"), None)
    assert read_connector(own, store, "notes", limits(tmp_path)) == (
        "connectors/notes.toml: v: must be 1."
    )


@pytest.mark.parametrize("keyword", ["anyOf", "propertyNames", "enum"])
def test_a_rule_over_all_the_arguments_cannot_have_some_taken_out(
    tmp_path: Path, keyword: str
) -> None:
    # Over all the arguments, such a rule would have to be read with the
    # fixed folder and the dropped share_with in place, and no check does.
    rules: dict[str, Any] = {
        "anyOf": [{"required": ["title"]}],
        "propertyNames": {"maxLength": 9},
        "enum": [{"title": "made-up", "folder": "inbox"}],
    }
    tool = {
        **CREATE_NOTE,
        "inputSchema": {**CREATE_NOTE["inputSchema"], keyword: rules[keyword]},
    }
    assert approved(mapping(tmp_path), {**TOOLS, "create_note": tool}) == (
        f"connectors/notes.toml: tool add_note: the check cannot read the top"
        f" level's {keyword} without share_with, folder."
    )


def test_a_rule_over_all_the_arguments_of_a_whole_tool_is_read(
    tmp_path: Path,
) -> None:
    tool: dict[str, Any] = {
        **LIST_NOTES,
        "inputSchema": {
            **LIST_NOTES["inputSchema"],
            "anyOf": [{"required": ["limit"]}, {"properties": {}}],
            "propertyNames": {"maxLength": 9},
        },
    }
    found = approved(mapping(tmp_path), {**TOOLS, "list_notes": tool})
    assert isinstance(found, ConnectorServer), found
    assert found.rows[0].arguments_schema["anyOf"] == tool["inputSchema"]["anyOf"]


def test_an_undo_s_gathered_list_gives_its_argument(tmp_path: Path) -> None:
    text = HTTP_FILE.replace(
        'from_result = { id = "/id" }',
        'from_result_items = { ids = ["/notes", "/id"] }',
    )
    many = {
        "type": "object",
        "properties": {"ids": {"type": "array", "items": {"type": "string"}}},
        "required": ["ids"],
    }
    tools = {**TOOLS, "delete_note": {**DELETE_NOTE, "inputSchema": many}}
    assert isinstance(approved(mapping(tmp_path, text), tools), ConnectorServer)
    assert approved(mapping(tmp_path, text), TOOLS) == (
        "connectors/notes.toml: tool add_note.undo: ids is not an argument of"
        " delete_note."
    )


@pytest.mark.parametrize(("own", "kept"), [(None, 3), (50, 3), (2, 2)])
def test_a_file_s_bound_on_a_list_holds_unless_the_server_s_is_lower(
    tmp_path: Path, own: int | None, kept: int
) -> None:
    tags: dict[str, Any] = {"type": "array", "items": {"type": "string"}}
    if own is not None:
        tags["maxItems"] = own
    tools = {**TOOLS, "create_note": with_property(CREATE_NOTE, "tags", tags)}
    text = HTTP_FILE.replace(
        "output_cap = 2000", "output_cap = 2000\nmost_items = { tags = 3 }"
    )
    found = approved(mapping(tmp_path, text), tools)
    assert isinstance(found, ConnectorServer), found
    properties = found.rows[1].arguments_schema["properties"]
    assert isinstance(properties, dict)
    assert properties["tags"] == {**tags, "maxItems": kept}
    # The server's own definition is left as it came.
    assert tags.get("maxItems") == own


@pytest.mark.parametrize("name", ["title", "no_such"])
def test_a_bound_is_only_for_a_list_the_model_sends(tmp_path: Path, name: str) -> None:
    text = HTTP_FILE.replace(
        "output_cap = 2000", f"output_cap = 2000\nmost_items = {{ {name} = 3 }}"
    )
    assert approved(mapping(tmp_path, text), TOOLS) == (
        f"connectors/notes.toml: tool add_note.most_items.{name}: is not a list"
        " the model sends."
    )


@pytest.mark.parametrize("own", [-1, "20", True, 10.0])
def test_a_server_s_bound_that_is_not_a_whole_number_is_refused_not_overwritten(
    tmp_path: Path, own: object
) -> None:
    tags = {"type": "array", "maxItems": own}
    tools = {**TOOLS, "create_note": with_property(CREATE_NOTE, "tags", tags)}
    text = HTTP_FILE.replace(
        "output_cap = 2000", "output_cap = 2000\nmost_items = { tags = 3 }"
    )
    assert approved(mapping(tmp_path, text), tools) == (
        "connectors/notes.toml: tool add_note: the check cannot read"
        " tags.maxItems as written."
    )


def test_a_gathered_list_must_go_to_a_list_of_the_undo_tool(tmp_path: Path) -> None:
    text = HTTP_FILE.replace(
        'from_result = { id = "/id" }', 'from_result_items = { id = ["/notes", "/id"] }'
    )
    assert approved(mapping(tmp_path, text), TOOLS) == (
        "connectors/notes.toml: tool add_note.undo.from_result_items.id:"
        " delete_note takes no list there."
    )


def test_the_tool_that_names_a_target_is_approved_with_the_row(tmp_path: Path) -> None:
    tools = {**TOOLS, "board_name": BOARD_NAME}
    server = approved(mapping(tmp_path, NAMED_FILE), tools)
    assert isinstance(server, ConnectorServer), server
    assert server.rows[1].named_by == "board_name"
    assert server.hashes["board_name"] == definition_hash(BOARD_NAME)
    assert "board_name" not in [row.server_tool for row in server.rows]


@pytest.mark.parametrize(
    ("properties", "required", "wrong"),
    [
        ({"id": {}}, [], "title is not an argument of board_name"),
        ({"title": {}, "id": {}}, ["id"], "nothing gives board_name its id"),
    ],
)
def test_the_tool_that_names_a_target_must_take_it_alone(
    tmp_path: Path, properties: dict[str, Any], required: list[str], wrong: str
) -> None:
    schema = {"type": "object", "properties": properties, "required": required}
    tools = {**TOOLS, "board_name": {**BOARD_NAME, "inputSchema": schema}}
    line = f"connectors/notes.toml: tool add_note.named_by: {wrong}."
    assert approved(mapping(tmp_path, NAMED_FILE), tools) == line


def test_a_file_whose_naming_tool_is_not_there_is_refused(tmp_path: Path) -> None:
    assert approved(mapping(tmp_path, NAMED_FILE), TOOLS) == (
        "connectors/notes.toml: tool add_note.named_by: the server has no tool"
        " board_name."
    )


def test_a_renamed_argument_takes_only_the_sending_by_itself_away(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    text = HTTP_FILE + SENDS
    note = with_property(CREATE_NOTE, "body", {"type": "string"})
    now = approved(mapping(tmp_path, text), {**TOOLS, "create_note": note})
    assert isinstance(now, ConnectorServer) and now.rows[1].sends is not None
    renamed = approved(mapping(tmp_path, text), TOOLS)
    assert isinstance(renamed, ConnectorServer) and renamed.rows[1].sends is None
    assert "notes__add_note" in caplog.text


def tool_with(*required: str, **properties: JsonObject) -> dict[str, Any]:
    """Give the tools with a create_note that takes these too."""
    schema = CREATE_NOTE["inputSchema"]
    inner = {**schema["properties"], **properties}
    needed = [*schema["required"], *required]
    changed = {**schema, "properties": inner, "required": needed}
    return {**TOOLS, "create_note": {**CREATE_NOTE, "inputSchema": changed}}


WITH_A_SHEET = HTTP_FILE.replace('target = ["title"]', SHEET_INTO)


def test_a_model_is_asked_for_a_sheet_and_never_for_the_file(tmp_path: Path) -> None:
    tools = tool_with("file", file=HANDED_FILE_SCHEMA)
    found = approved(mapping(tmp_path, WITH_A_SHEET), tools)
    assert isinstance(found, ConnectorServer), found
    row = found.rows[1]
    properties: Any = row.arguments_schema["properties"]
    assert row.sheet_into == "file"
    assert "file" not in properties and properties["sheet"]["type"] == "string"
    assert row.arguments_schema["required"] == ["title", "sheet"]


@pytest.mark.parametrize(
    ("tools", "line"),
    [
        (TOOLS, "file does not hold a file that the app made"),
        (
            tool_with("file", file={"type": "string"}),
            "file does not hold a file that the app made",
        ),
        (tool_with(file=HANDED_FILE_SCHEMA), "file must be required"),
        (
            tool_with("file", file=HANDED_FILE_SCHEMA, sheet={"type": "string"}),
            "the tool has an argument sheet of its own",
        ),
    ],
    ids=[
        "no such argument",
        "a server's own",
        "left out at will",
        "a sheet of its own",
    ],
)
def test_a_sheet_s_file_goes_only_where_the_app_s_own_tool_takes_one(
    tmp_path: Path, tools: dict[str, Any], line: str
) -> None:
    assert approved(mapping(tmp_path, WITH_A_SHEET), tools) == (
        f"connectors/notes.toml: tool add_note.sheet_into: {line}."
    )


def test_a_tool_that_lost_one_of_its_texts_sends_nothing_by_itself(
    tmp_path: Path,
) -> None:
    text = HTTP_FILE + SENDS.replace('["body"]', '["body", "footer"]')
    note = with_property(CREATE_NOTE, "body", {"type": "string"})
    fitted = approved(mapping(tmp_path, text), {**TOOLS, "create_note": note})
    assert isinstance(fitted, ConnectorServer) and fitted.rows[1].sends is None
