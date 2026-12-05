"""The check of a call's arguments against its tool's schema, sentence by sentence."""

import pytest

from lamplighter.core.arguments_check import problems, unsupported
from lamplighter.ports import JsonObject

SHELL: JsonObject = {
    "type": "object",
    "properties": {
        "command": {"type": "string", "minLength": 1, "maxLength": 10},
        "timeout_s": {"type": "integer", "minimum": 1, "maximum": 600},
        "target": {"type": "string", "enum": ["content", "names"]},
        "ratio": {"type": "number", "minimum": 0.5},
        "flag": {"type": "boolean"},
        "nothing": {"type": "null"},
        "inner": {
            "type": "object",
            "properties": {"depth": {"type": "integer"}},
            "required": ["depth"],
            "additionalProperties": False,
        },
    },
    "required": ["command"],
    "additionalProperties": False,
}


@pytest.mark.parametrize(
    ("arguments", "found"),
    [
        ({"command": "ls"}, ()),
        ({"command": "ls", "timeout_s": 600, "ratio": 0.5}, ()),
        ({"command": "ls", "ratio": 2}, ()),
        ({"command": "ls", "target": "names", "flag": False}, ()),
        ({"command": "ls", "nothing": None}, ()),
        ({"command": "ls", "inner": {"depth": 3}}, ()),
        ({}, ("command: is required",)),
        ({"command": 5}, ("command: must be a string, not an integer",)),
        ({"command": ""}, ("command: must have at least 1 characters",)),
        ({"command": "x" * 11}, ("command: must have at most 10 characters",)),
        (
            {"command": "ls", "timeout_s": "5"},
            ("timeout_s: must be an integer, not a string",),
        ),
        (
            {"command": "ls", "timeout_s": True},
            ("timeout_s: must be an integer, not a boolean",),
        ),
        (
            {"command": "ls", "timeout_s": 5.0},
            ("timeout_s: must be an integer, not a number",),
        ),
        ({"command": "ls", "timeout_s": 0}, ("timeout_s: must be at least 1",)),
        ({"command": "ls", "timeout_s": 601}, ("timeout_s: must be at most 600",)),
        ({"command": "ls", "ratio": 0.25}, ("ratio: must be at least 0.5",)),
        ({"command": "ls", "ratio": True}, ("ratio: must be a number, not a boolean",)),
        (
            {"command": "ls", "target": "lines"},
            ('target: must be one of "content", "names"',),
        ),
        ({"command": "ls", "flag": 1}, ("flag: must be a boolean, not an integer",)),
        ({"command": "ls", "nothing": 0}, ("nothing: must be null, not an integer",)),
        ({"command": "ls", "extra": 1}, ("extra: is not an argument of this tool",)),
        ({"command": "ls", "inner": {}}, ("inner.depth: is required",)),
        (
            {"command": "ls", "inner": {"depth": "deep", "wide": 2}},
            (
                "inner.depth: must be an integer, not a string",
                "inner.wide: is not an argument of this tool",
            ),
        ),
        (
            {"command": "ls", "inner": []},
            ("inner: must be an object, not an array",),
        ),
    ],
)
def test_each_keyword_passes_what_fits_and_names_what_does_not(
    arguments: JsonObject, found: tuple[str, ...]
) -> None:
    assert problems(SHELL, arguments) == found


def test_the_missing_names_come_first_then_each_given_argument_in_order() -> None:
    schema: JsonObject = {
        "type": "object",
        "properties": {"a": {"type": "string"}, "b": {"type": "string"}},
        "required": ["b", "a"],
        "additionalProperties": False,
    }
    assert problems(schema, {"z": 1, "y": 2}) == (
        "b: is required",
        "a: is required",
        "z: is not an argument of this tool",
        "y: is not an argument of this tool",
    )


def test_one_value_gives_its_bounds_and_its_length_in_that_order() -> None:
    schema: JsonObject = {
        "type": "object",
        "properties": {
            "word": {"type": "string", "enum": ["tea"], "maxLength": 2},
        },
    }
    assert problems(schema, {"word": "coffee"}) == (
        'word: must be one of "tea"',
        "word: must have at most 2 characters",
    )


def test_a_value_of_the_wrong_type_gets_only_the_type_sentence() -> None:
    schema: JsonObject = {
        "type": "object",
        "properties": {"n": {"type": "integer", "minimum": 5, "enum": [7]}},
    }
    assert problems(schema, {"n": "3"}) == ("n: must be an integer, not a string",)


def test_an_enum_keeps_true_apart_from_one() -> None:
    schema: JsonObject = {
        "type": "object",
        "properties": {"n": {"enum": [1]}},
    }
    assert problems(schema, {"n": True}) == ("n: must be one of 1",)
    assert problems(schema, {"n": 1}) == ()


def test_an_argument_that_is_not_listed_passes_when_the_schema_allows_more() -> None:
    schema: JsonObject = {"type": "object", "properties": {}}
    assert problems(schema, {"anything": [1, 2]}) == ()


def test_a_whole_schema_of_the_checked_keywords_is_understood() -> None:
    assert unsupported(SHELL) == ()


@pytest.mark.parametrize(
    ("schema", "named"),
    [
        (
            {"type": "object", "properties": {"p": {"type": "string", "pattern": "a"}}},
            ("p.pattern",),
        ),
        ({"type": "object", "oneOf": []}, ("oneOf",)),
        ({"type": "object", "anyOf": []}, ("anyOf as written",)),
        ({"type": "object", "anyOf": [True]}, ("anyOf as written",)),
        (
            {"type": "object", "anyOf": [{"type": "string", "pattern": "a"}]},
            ("anyOf[0].pattern",),
        ),
        (
            {"type": "object", "additionalProperties": {"pattern": "a"}},
            ("additionalProperties.pattern",),
        ),
        (
            {"type": "object", "propertyNames": {"pattern": "a"}},
            ("propertyNames.pattern",),
        ),
        ({"type": "object", "propertyNames": True}, ("propertyNames as written",)),
        (
            {"type": "object", "properties": {"l": {"items": {"uniqueItems": True}}}},
            ("l.items.uniqueItems",),
        ),
        (
            {"type": "object", "properties": {"l": {"items": [{"type": "string"}]}}},
            ("l.items as written",),
        ),
        (
            {"type": "object", "properties": {"t": {"type": ["string", "string"]}}},
            ("t.type as written",),
        ),
        (
            {"type": "object", "properties": {"t": {"type": ["string", "text"]}}},
            ("t.type as written",),
        ),
        ({"type": "object", "properties": {"t": {"type": []}}}, ("t.type as written",)),
        (
            {"type": "object", "properties": {"l": {"minItems": -1}}},
            ("l.minItems as written",),
        ),
        (
            {"type": "object", "properties": {"d": {"deprecated": "yes"}}},
            ("d.deprecated as written",),
        ),
        (
            {"type": "object", "properties": {"h": {"x-mcp-header": 7}}},
            ("h.x-mcp-header as written",),
        ),
        (
            {"type": "object", "properties": {"e": {"examples": "made-up"}}},
            ("e.examples as written",),
        ),
        (
            {"type": "object", "properties": {"c": {"$comment": 7}}},
            ("c.$comment as written",),
        ),
        (
            {"type": "object", "properties": {"f": {"format": ["date-time"]}}},
            ("f.format as written",),
        ),
        (
            {"type": "object", "properties": {"r": {"readOnly": "yes"}}},
            ("r.readOnly as written",),
        ),
        (
            {
                "type": "object",
                "properties": {"k": {"x-google-enum-descriptions": [7]}},
            },
            ("k.x-google-enum-descriptions as written",),
        ),
        (
            {
                "type": "object",
                "properties": {"k": {"x-google-enum-descriptions": "a"}},
            },
            ("k.x-google-enum-descriptions as written",),
        ),
        (
            {"type": "object", "properties": {"p": {"$ref": "#/$defs/Place"}}},
            ("p.$ref",),
        ),
        ({"type": "object", "$defs": {}}, ("$defs",)),
        (
            {"type": "object", "additionalProperties": 7},
            ("additionalProperties as written",),
        ),
        ({"properties": {}}, ("the top level is not an object schema",)),
        ({"type": "object", "properties": {"x": True}}, ("properties.x as written",)),
    ],
)
def test_a_keyword_the_check_does_not_know_is_named(
    schema: JsonObject, named: tuple[str, ...]
) -> None:
    assert unsupported(schema) == named


def test_a_description_and_a_title_are_ignored() -> None:
    schema: JsonObject = {
        "type": "object",
        "title": "Shell",
        "description": "Run one command.",
        "properties": {"c": {"type": "string", "description": "The command."}},
    }
    assert unsupported(schema) == ()
    assert problems(schema, {"c": "ls"}) == ()


LISTS: JsonObject = {
    "type": "object",
    "properties": {
        "labels": {
            "type": "array",
            "items": {"type": "string", "maxLength": 3},
            "minItems": 1,
            "maxItems": 2,
        },
        "rows": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"n": {"type": "integer"}},
                "required": ["n"],
            },
        },
        "note": {"type": ["string", "null"]},
    },
}


@pytest.mark.parametrize(
    ("arguments", "found"),
    [
        ({"labels": ["a", "bc"], "note": None, "rows": [{"n": 1}]}, ()),
        ({"note": "made-up"}, ()),
        ({"labels": []}, ("labels: must have at least 1 items",)),
        ({"labels": ["a", "b", "c"]}, ("labels: must have at most 2 items",)),
        ({"labels": ["a", 2]}, ("labels[1]: must be a string, not an integer",)),
        ({"labels": ["long"]}, ("labels[0]: must have at most 3 characters",)),
        ({"rows": [{"n": 1}, {}]}, ("rows[1].n: is required",)),
        ({"labels": "a"}, ("labels: must be an array, not a string",)),
        ({"note": 3}, ("note: must be a string or null, not an integer",)),
    ],
)
def test_a_list_has_each_item_checked_and_a_type_list_takes_any_of_its_types(
    arguments: JsonObject, found: tuple[str, ...]
) -> None:
    assert unsupported(LISTS) == ()
    assert problems(LISTS, arguments) == found


def test_the_keywords_that_assert_nothing_are_passed_over() -> None:
    schema: JsonObject = {
        "type": "object",
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$comment": "Made-up.",
        "properties": {
            "owner": {
                "type": "string",
                "default": "made-up",
                "examples": ["made-up-org"],
                "deprecated": False,
                "x-mcp-header": "Owner",
            },
            "since": {"type": "string", "format": "date-time"},
            "size": {"type": "integer", "format": "int32", "readOnly": True},
            "kind": {
                "type": "string",
                "enum": ["a", "b"],
                "x-google-enum-descriptions": ["The first.", "The second."],
            },
        },
    }
    assert unsupported(schema) == ()
    # A default is the server's to use: a call that leaves the argument out
    # passes, and one that sends another value is still checked.
    assert problems(schema, {}) == ()
    assert problems(schema, {"owner": 7}) == (
        "owner: must be a string, not an integer",
    )
    # A format is the server's to read: a text that is not a date passes
    # here, and only the type around it is checked.
    assert problems(schema, {"since": "made-up", "size": 3}) == ()
    assert problems(schema, {"size": "3"}) == (
        "size: must be an integer, not a string",
    )
    assert problems(schema, {"kind": "c"}) == ('kind: must be one of "a", "b"',)


ROWS: JsonObject = {
    "type": "object",
    "properties": {
        "rows": {"type": "array", "items": {"type": "object", "required": ["a"]}}
    },
}


@pytest.mark.parametrize(
    ("count", "last"),
    [
        (20, "rows[19].a: is required"),
        (21, "and 1 more problem"),
        (16_000, "and 15,980 more problems"),
    ],
)
def test_past_twenty_problems_one_sentence_counts_the_rest(
    count: int, last: str
) -> None:
    empty: JsonObject = {}
    found = problems(ROWS, {"rows": [empty] * count})
    assert len(found) == min(count, 21)
    assert found[0] == "rows[0].a: is required"
    assert found[-1] == last


def test_a_long_name_the_model_made_up_is_cut_in_its_sentence() -> None:
    schema: JsonObject = {"type": "object", "additionalProperties": False}
    found = problems(schema, {"x" * 100_000: 1})
    assert found == (f"{'x' * 64}...: is not an argument of this tool",)


# A made-up tool shaped like a page-making server's: each page holds a map
# from any name to one of four kinds of value.
PAGES: JsonObject = {
    "type": "object",
    "properties": {
        "pages": {
            "type": "array",
            "maxItems": 2,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "fields": {
                        "type": "object",
                        "propertyNames": {"type": "string", "maxLength": 8},
                        "additionalProperties": {
                            "anyOf": [
                                {"type": "string"},
                                {"type": "number"},
                                {
                                    "type": "array",
                                    "items": {
                                        "anyOf": [
                                            {"type": "string"},
                                            {
                                                "type": "object",
                                                "required": ["id"],
                                                "additionalProperties": {},
                                                "properties": {
                                                    "id": {"type": "string"}
                                                },
                                            },
                                        ]
                                    },
                                },
                                {"type": "null"},
                            ]
                        },
                    },
                    "content": {"type": "string"},
                },
            },
        }
    },
}


@pytest.mark.parametrize(
    ("arguments", "found"),
    [
        ({"pages": [{"fields": {"title": "made-up", "size": 3, "gone": None}}]}, ()),
        (
            {"pages": [{"fields": {"files": ["a", {"id": "made-up", "more": 1}]}}]},
            (),
        ),
        (
            {"pages": [{"fields": {"title": True}}]},
            ("pages[0].fields.title: fits none of the 4 forms it may take",),
        ),
        (
            {"pages": [{"fields": {"files": [{"name": "made-up"}]}}]},
            ("pages[0].fields.files: fits none of the 4 forms it may take",),
        ),
        (
            {"pages": [{"fields": {"much-too-long": "made-up"}}]},
            ("pages[0].fields.much-too-long's name: must have at most 8 characters",),
        ),
        (
            {"pages": [{"content": "made-up", "extra": 1}]},
            ("pages[0].extra: is not an argument of this tool",),
        ),
    ],
)
def test_a_map_of_names_to_one_of_several_forms_is_checked(
    arguments: JsonObject, found: tuple[str, ...]
) -> None:
    assert unsupported(PAGES) == ()
    assert problems(PAGES, arguments) == found


def test_any_of_and_the_keywords_beside_it_both_apply() -> None:
    schema: JsonObject = {
        "type": "object",
        "properties": {
            "size": {
                "type": "integer",
                "minimum": 1,
                "anyOf": [{"maximum": 5}, {"minimum": 10}],
            }
        },
    }
    assert unsupported(schema) == ()
    assert problems(schema, {"size": 3}) == ()
    assert problems(schema, {"size": 12}) == ()
    assert problems(schema, {"size": 7}) == (
        "size: fits none of the 2 forms it may take",
    )
    assert problems(schema, {"size": 0}) == ("size: must be at least 1",)
    assert problems(schema, {"size": "3"}) == (
        "size: must be an integer, not a string",
    )


def test_a_long_name_is_cut_in_its_name_s_sentence() -> None:
    schema: JsonObject = {
        "type": "object",
        "properties": {"fields": {"type": "object", "propertyNames": {"maxLength": 3}}},
    }
    long = "n" * 100
    assert problems(schema, {"fields": {long: 1}}) == (
        f"fields.{'n' * 64}...'s name: must have at most 3 characters",
    )


def test_a_schema_for_other_names_leaves_the_listed_ones_to_their_own() -> None:
    schema: JsonObject = {
        "type": "object",
        "properties": {
            "fields": {
                "type": "object",
                "properties": {"title": {"type": "string"}},
                "propertyNames": {"maxLength": 5},
                "additionalProperties": {"type": "integer"},
            }
        },
    }
    assert problems(schema, {"fields": {"title": "made-up", "size": 3}}) == ()
    assert problems(schema, {"fields": {"size": "3"}}) == (
        "fields.size: must be an integer, not a string",
    )


def test_a_listed_name_is_held_to_the_names_rule_too() -> None:
    schema: JsonObject = {
        "type": "object",
        "properties": {
            "fields": {
                "type": "object",
                "properties": {"subtitle": {"type": "string"}},
                "propertyNames": {"maxLength": 5},
            }
        },
    }
    assert problems(schema, {"fields": {"subtitle": "made-up"}}) == (
        "fields.subtitle's name: must have at most 5 characters",
    )


def nested_forms(outer: int, inner: int) -> JsonObject:
    inside: JsonObject = {"anyOf": [{"type": "string"}] * inner}
    return {
        "type": "object",
        "properties": {"x": {"anyOf": [{"type": "array", "items": inside}] * outer}},
    }


def test_forms_nested_up_to_sixty_four_in_all_are_read() -> None:
    assert unsupported(nested_forms(8, 8)) == ()


def test_forms_nested_past_sixty_four_in_all_are_named() -> None:
    assert unsupported(nested_forms(8, 9)) == tuple(
        f"x.anyOf[{place}].items.anyOf nested past 64 forms in all"
        for place in range(8)
    )


def test_forms_are_counted_through_the_properties_of_a_form() -> None:
    inside: JsonObject = {"anyOf": [{"type": "string"}] * 9}
    form: JsonObject = {"type": "object", "properties": {"p": inside}}
    schema: JsonObject = {
        "type": "object",
        "properties": {"x": {"anyOf": [form] * 8}},
    }
    assert unsupported(schema) == tuple(
        f"x.anyOf[{place}].p.anyOf nested past 64 forms in all" for place in range(8)
    )
