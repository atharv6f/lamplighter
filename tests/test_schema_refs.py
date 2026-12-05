"""Writing a schema's shared definitions out where its pointers use them."""

from typing import Any

import pytest

from lamplighter.app.schema_refs import inlined
from lamplighter.ports import JsonObject

PLACE: JsonObject = {
    "type": "object",
    "description": "A place.",
    "properties": {"city": {"type": "string"}},
    "required": ["city"],
}


def with_defs(properties: dict[str, Any], defs: dict[str, Any]) -> JsonObject:
    return {"type": "object", "properties": properties, "$defs": defs}


def test_a_schema_with_no_defs_comes_back_as_it_is() -> None:
    schema: JsonObject = {
        "type": "object",
        "properties": {"at": {"$ref": "#/$defs/Place"}},
    }
    assert inlined(schema) is schema


def test_each_pointer_is_replaced_by_a_copy_of_its_definition() -> None:
    schema = with_defs(
        {
            "from": {"$ref": "#/$defs/Place"},
            "stops": {"type": "array", "items": {"$ref": "#/$defs/Place"}},
        },
        {"Place": PLACE},
    )
    assert inlined(schema) == {
        "type": "object",
        "properties": {"from": PLACE, "stops": {"type": "array", "items": PLACE}},
    }
    # The schema as sent is left alone.
    assert schema["properties"] == {
        "from": {"$ref": "#/$defs/Place"},
        "stops": {"type": "array", "items": {"$ref": "#/$defs/Place"}},
    }


def test_a_definition_that_points_to_another_is_written_out_whole() -> None:
    schema = with_defs(
        {"trip": {"$ref": "#/$defs/Trip"}},
        {
            "Trip": {"type": "object", "properties": {"to": {"$ref": "#/$defs/Place"}}},
            "Place": PLACE,
        },
    )
    assert inlined(schema) == {
        "type": "object",
        "properties": {"trip": {"type": "object", "properties": {"to": PLACE}}},
    }


def test_the_keywords_beside_a_pointer_are_kept_and_its_description_wins() -> None:
    schema = with_defs(
        {
            "at": {
                "$ref": "#/$defs/Place",
                "description": "Where to meet.",
                "deprecated": True,
            }
        },
        {"Place": PLACE},
    )
    assert inlined(schema) == {
        "type": "object",
        "properties": {
            "at": {**PLACE, "description": "Where to meet.", "deprecated": True}
        },
    }


def test_a_title_beside_a_pointer_is_kept() -> None:
    schema = with_defs(
        {"at": {"$ref": "#/$defs/Place", "title": "Meeting place"}}, {"Place": PLACE}
    )
    assert inlined(schema) == {
        "type": "object",
        "properties": {"at": {**PLACE, "title": "Meeting place"}},
    }


def test_a_pointer_where_the_check_reads_no_schema_is_left_for_it_to_name() -> None:
    schema = with_defs({"at": {"anyOf": [{"$ref": "#/$defs/Place"}]}}, {"Place": PLACE})
    assert inlined(schema) == {
        "type": "object",
        "properties": {"at": {"anyOf": [{"$ref": "#/$defs/Place"}]}},
    }


def test_defs_further_in_are_left_for_the_check_to_name() -> None:
    inner = {"type": "object", "$defs": {"Place": PLACE}}
    schema = with_defs({"at": inner}, {})
    assert inlined(schema) == {"type": "object", "properties": {"at": inner}}


@pytest.mark.parametrize(
    ("schema", "line"),
    [
        (
            with_defs({"at": {"$ref": "#/$defs/Nowhere"}}, {"Place": PLACE}),
            "at.$ref as written",
        ),
        (
            with_defs({"at": {"$ref": "#/definitions/Place"}}, {"Place": PLACE}),
            "at.$ref as written",
        ),
        (with_defs({"at": {"$ref": 7}}, {"Place": PLACE}), "at.$ref as written"),
        (
            with_defs({"at": {"$ref": "#/$defs/Place/properties"}}, {"Place": PLACE}),
            "at.$ref as written",
        ),
        (
            with_defs({"at": {"$ref": "#/$defs/a~1b"}}, {"a~1b": PLACE}),
            "at.$ref as written",
        ),
        (
            with_defs({"at": {"$ref": "#/$defs/a%20b"}}, {"a%20b": PLACE}),
            "at.$ref as written",
        ),
        (
            with_defs(
                {"l": {"type": "array", "items": {"$ref": "#/$defs/X"}}},
                {"Place": PLACE},
            ),
            "l.items.$ref as written",
        ),
        (
            with_defs(
                {"at": {"$ref": "#/$defs/Place", "type": "string"}}, {"Place": PLACE}
            ),
            "at.type beside $ref as written",
        ),
        (
            # Beside the pointer, `false` allows no name at all; joined to the
            # definition's properties, it would allow `city`.
            with_defs(
                {"at": {"$ref": "#/$defs/Place", "additionalProperties": False}},
                {"Place": PLACE},
            ),
            "at.additionalProperties beside $ref as written",
        ),
        (
            with_defs(
                {"at": {"$ref": "#/$defs/Place", "type": "object"}}, {"Place": PLACE}
            ),
            "at.type beside $ref as written",
        ),
        (with_defs({"at": {"$ref": None}}, {"Place": PLACE}), "at.$ref as written"),
        (
            with_defs(
                {"at": {"$ref": "#/$defs/Loop"}},
                {
                    "Loop": {
                        "type": "object",
                        "properties": {"x": {"$ref": "#/$defs/Loop"}},
                    }
                },
            ),
            "$defs.Loop refers to itself",
        ),
        (
            with_defs(
                {"at": {"$ref": "#/$defs/A"}},
                {
                    "A": {"type": "array", "items": {"$ref": "#/$defs/B"}},
                    "B": {"type": "array", "items": {"$ref": "#/$defs/A"}},
                },
            ),
            "$defs.A refers to itself",
        ),
        ({"type": "object", "$defs": []}, "$defs as written"),
        ({"type": "object", "$defs": {"Place": "a place"}}, "$defs as written"),
    ],
)
def test_a_part_that_cannot_be_written_out_is_named(
    schema: JsonObject, line: str
) -> None:
    assert inlined(schema) == line


def test_a_name_used_twice_side_by_side_is_not_a_loop() -> None:
    schema = with_defs(
        {"from": {"$ref": "#/$defs/Place"}, "to": {"$ref": "#/$defs/Place"}},
        {"Place": PLACE},
    )
    assert inlined(schema) == {
        "type": "object",
        "properties": {"from": PLACE, "to": PLACE},
    }


def big_copies(note: str) -> JsonObject:
    # Four pointers to one definition. Its text is 34 bytes around the
    # note, so four copies of a 65,502-byte note are 262,144 bytes.
    big = {"type": "string", "description": note}
    pointer = {"$ref": "#/$defs/Big"}
    return with_defs({name: pointer for name in "abcd"}, {"Big": big})


@pytest.mark.parametrize("note", ["a" * 65_502, "\u00e9" * 32_751])
def test_copies_up_to_the_byte_bound_are_written_out(note: str) -> None:
    assert isinstance(inlined(big_copies(note)), dict)


# "é" is two bytes in UTF-8, so its note is past the bound by its bytes
# though it has half as many characters.
@pytest.mark.parametrize("note", ["a" * 65_503, "\u00e9" * 32_751 + "a"])
def test_copies_past_the_byte_bound_are_refused(note: str) -> None:
    assert inlined(big_copies(note)) == "copies of $defs over 262,144 bytes of text"


def test_copies_that_double_at_each_step_are_refused_by_their_bytes() -> None:
    # Each definition uses the next one twice, so a schema of a few
    # hundred bytes would write out to thousands of copies of the last.
    defs: dict[str, Any] = {"D20": {"type": "string", "enum": ["a" * 100]}}
    for step in range(20):
        nxt = {"$ref": f"#/$defs/D{step + 1}"}
        defs[f"D{step}"] = {"type": "object", "properties": {"a": nxt, "b": nxt}}
    schema = with_defs({"x": {"$ref": "#/$defs/D0"}}, defs)
    assert inlined(schema) == "copies of $defs over 262,144 bytes of text"


def test_a_chain_of_definitions_past_the_level_bound_is_refused() -> None:
    # Each definition puts the next one a property further in: two levels
    # a step, so 33 steps pass 64 levels.
    defs: dict[str, Any] = {"D33": {"type": "string"}}
    for step in range(33):
        nxt = {"$ref": f"#/$defs/D{step + 1}"}
        defs[f"D{step}"] = {"type": "object", "properties": {"a": nxt}}
    schema = with_defs({"x": {"$ref": "#/$defs/D0"}}, defs)
    found = inlined(schema)
    assert isinstance(found, str)
    assert found.endswith("$ref nests more than 64 deep")
    defs["D31"] = {"type": "string"}
    assert isinstance(inlined(schema), dict)
