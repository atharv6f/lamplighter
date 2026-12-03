"""The hash of a tool's definition, which your review pins and live tools must keep."""

import hashlib

from lamplighter.ports import JsonObject, definition_hash

TOOL: JsonObject = {
    "name": "create_note",
    "title": "Create a note",
    "description": "Make a made-up note.",
    "inputSchema": {
        "type": "object",
        "properties": {"title": {"type": "string", "description": "Its title."}},
    },
    "outputSchema": {"type": "object"},
    "annotations": {"readOnlyHint": False},
    "_meta": {"made-up": 1},
    "icons": [{"src": "https://example.invalid/icon.png"}],
}


def test_it_is_the_sha256_of_the_read_parts_saved_with_sorted_keys() -> None:
    kept = (
        '{"annotations":{"readOnlyHint":false},"description":"Make a made-up note.",'
        '"inputSchema":{"properties":{"title":{"description":"Its title.",'
        '"type":"string"}},"type":"object"},"name":"create_note",'
        '"outputSchema":{"type":"object"},"title":"Create a note"}'
    )
    assert definition_hash(TOOL) == hashlib.sha256(kept.encode()).hexdigest()


def test_the_order_of_keys_and_the_parts_no_one_reads_change_nothing() -> None:
    reordered = dict(reversed(list(TOOL.items())))
    assert definition_hash(reordered) == definition_hash(TOOL)
    plain = {key: value for key, value in TOOL.items() if key not in ("_meta", "icons")}
    assert definition_hash(plain) == definition_hash(TOOL)


def test_a_word_of_an_argument_or_a_hint_changes_it() -> None:
    worded = {
        **TOOL,
        "inputSchema": {
            "type": "object",
            "properties": {"title": {"type": "string", "description": "Its name."}},
        },
    }
    hinted = {**TOOL, "annotations": {"readOnlyHint": True}}
    assert len({definition_hash(t) for t in (TOOL, worded, hinted)}) == 3
