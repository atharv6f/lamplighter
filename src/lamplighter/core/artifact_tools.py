"""The artifact tools as the model is told of them: make, read, change, find and fill.

They run in core over the artifact stores, as memory's tools do, and never
through the tool provider. Each is a read to the policy, so none asks you:
an artifact stays on this Mac, every version of it is kept, and Delete is one
press. Sending one anywhere is another tool's work, which asks.
"""

import hashlib
from collections.abc import Collection, Mapping, Sequence
from dataclasses import replace

from lamplighter.core.artifact_tabs import LONGEST_NAME
from lamplighter.core.fill_sheet import FILL_SHEET
from lamplighter.core.fill_sheet import SPEC as FILL_SPEC
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import (
    ArtifactForm,
    ArtifactType,
    JsonObject,
    JsonValue,
    ToolEntry,
    ToolSpec,
    json_in_order,
)

MAKE_ARTIFACT = "make_artifact"
READ_ARTIFACT = "read_artifact"
CHANGE_ARTIFACT = "change_artifact"
FIND_ARTIFACTS = "find_artifacts"
ARTIFACT_TOOL_NAMES = frozenset(
    {MAKE_ARTIFACT, READ_ARTIFACT, CHANGE_ARTIFACT, FIND_ARTIFACTS, FILL_SHEET}
)
# Those that save something, though no row of the effect ledger says so.
SAVING_ARTIFACT_TOOLS = frozenset({MAKE_ARTIFACT, CHANGE_ARTIFACT, FILL_SHEET})
# The target every such call is decided on, set by core and never by a tool
# provider.
ARTIFACT_TARGET = "artifacts"
# The most changes one call may hold.
MOST_CHANGES = 40
# A whole document with its ids is given up to about 24,000 characters, and a
# longer one as a list, so this cuts only what one part alone makes long.
_OUTPUT_CAP = 48_000
_MOST_ID_CHARS = 20
_MOST_TITLE_CHARS = 256
_MOST_SEARCH_CHARS = 256
_MOST_TEXT_CHARS = 400_000

_KINDS: dict[ArtifactType, str] = {
    # Measured with a model on this Mac: it drew 3 of 3 diagrams with signs, before it
    # had read that a document can hold one.
    "document": (
        "a document (a report, a letter, notes, a plan. It can hold tables, charts and"
        " diagrams: call with type alone first for one with a chart or a diagram, which"
        " code draws)"
    ),
    # Measured with a model on this Mac: named only "slides", it wrote 3 of 8 decks as
    # Markdown before it was told how, and each was written a second time. Named
    # like this it asked first in 8 of 8.
    "slides": (
        "slides (always call with type alone first: they are written in a way of their"
        " own)"
    ),
    "sheet": "a sheet (rows and columns, with formulas, but no button and no chart)",
    "page": (
        "a page (something to press or look at, such as a calculator, a log to fill in"
        " or a chart, over a sheet when it keeps something)"
    ),
    "whiteboard": "a whiteboard (boxes and arrows)",
}

# Every type there is. A run is told of those it has a form for.
ARTIFACT_KINDS: tuple[ArtifactType, ...] = tuple(_KINDS)


def artifact_entries(types: Collection[ArtifactType]) -> tuple[ToolEntry, ...]:
    """Give the entries of the four tools, for the types that can be made."""
    ordered: list[ArtifactType] = [name for name in ARTIFACT_KINDS if name in types]
    return _entries(_change(ordered), _find(), _make(ordered), _read())


def job_artifact_entries(types: Collection[ArtifactType]) -> tuple[ToolEntry, ...]:
    """Give the entries for a job's run, which can fill a sheet with a look-up too.

    Only a job looks the same thing up again, so no chat is told of that one.
    """
    fill = _entries(FILL_SPEC) if "sheet" in types else ()
    return (*artifact_entries(types), *fill)


def _entries(*specs: ToolSpec) -> tuple[ToolEntry, ...]:
    return tuple(
        ToolEntry(
            spec=spec,
            action_class="read",
            output_cap=_OUTPUT_CAP,
            # Text from outside can be in an artifact. A result says when it
            # holds none of it.
            taints=True,
            outward=False,
            outside=True,
            seen_by_others=False,
        )
        for spec in specs
    )


def with_artifacts(
    entries: Sequence[ToolEntry], added: Sequence[ToolEntry]
) -> tuple[ToolEntry, ...]:
    """Give the entries with those of the artifact tools, by name.

    Raises ValueError when another tool has one of their names, since a call
    could then reach either one.
    """
    taken = sorted(ARTIFACT_TOOL_NAMES & {entry.spec.name for entry in entries})
    if taken:
        raise ValueError(
            f"a tool is named {taken[0]}, which artifacts use: rename the tool"
        )
    return tuple(sorted((*entries, *added), key=lambda entry: entry.spec.name))


def artifact_run_spec(
    spec: RunSpec, forms: Mapping[ArtifactType, ArtifactForm]
) -> RunSpec:
    """Give the spec of a run that can make artifacts of these forms. Pure.

    Its config id is worked out from `spec`'s, the tools and what each form
    tells a model, so a run found open after those words changed is ended,
    and not carried on under words it did not start with.
    """
    told: JsonObject = {name: form.how_to for name, form in sorted(forms.items())}
    entries = job_artifact_entries if spec.for_job else artifact_entries
    tools: list[JsonValue] = [
        {"name": each.name, "text": each.description, "takes": each.arguments_schema}
        for each in (entry.spec for entry in entries(forms.keys()))
    ]
    hashed = json_in_order({"artifacts": spec.config_id, "tools": tools, "told": told})
    config_id = hashlib.sha256(hashed.encode("utf-8")).hexdigest()
    return replace(spec, config_id=config_id, artifact_types=tuple(sorted(forms)))


def _make(types: Sequence[ArtifactType]) -> ToolSpec:
    kinds = "; ".join(_KINDS[each] for each in types)
    return ToolSpec(
        name=MAKE_ARTIFACT,
        description=(
            "Make something for the user to keep, open beside the chat and send on:"
            f" {kinds}. Use it when what they want is longer than an answer or is"
            " meant to be used again. What this chat has, from any model, is yours to"
            " change: make a second one only if asked for one more or another type."
            " Call it with type alone first: the answer says how to write one. To make"
            " a sheet from an Excel or CSV file, or a document from a Word file, that"
            " the user added, give file and no text: code copies every row and formula,"
            " or every word."
            " Do so too when they want more in it, such as a new row or a sum for"
            " each kind, and add that next with change_artifact. A sheet works its sums"
            " out itself, so never add a file up with another tool first. It"
            " asks nothing and sends nothing. Afterwards say in one line what you"
            " made, and don't repeat its text in the chat."
        ),
        arguments_schema=_object(
            {
                "type": {"type": "string", "enum": list(types)},
                "title": _text("What it is called, in a few words.", _MOST_TITLE_CHARS),
                "text": _text(
                    "All of it, written as you were told. Leave it out until you were.",
                    _MOST_TEXT_CHARS,
                ),
                "file": {
                    "type": "integer",
                    "minimum": 1,
                    "description": "The number of the file to make it from.",
                },
                "look": _look(),
            },
            "type",
        ),
    )


def _read() -> ToolSpec:
    return ToolSpec(
        name=READ_ARTIFACT,
        description=(
            "Read something made earlier, such as a document, with its version and"
            " the id of each part. A long one is given as a list of what is in it:"
            " read a line of the list by its id. Read it before you change it."
        ),
        arguments_schema=_object({"id": _id(), "part": _part("Only this part.")}, "id"),
    )


def _change(types: Sequence[ArtifactType]) -> ToolSpec:
    return ToolSpec(
        name=CHANGE_ARTIFACT,
        description=(
            "Change something made earlier, and leave the rest as it is. Every"
            " version is kept, so it asks nothing. Give the version you read. Prefer"
            " small changes: replace for words, write for a part, add, remove and"
            " move for whole parts. A change to a part that somebody else changed"
            " since that version is refused, and nothing is saved. To go back to an"
            " earlier version give back_to, and never write it again yourself. You"
            " can't delete one: the user can, in the three dots over it in the Mac"
            " app."
        ),
        arguments_schema=_object(
            {
                "id": _id(),
                "version": {
                    "type": "integer",
                    "minimum": 1,
                    "description": "The version you read.",
                },
                "back_to": {
                    "type": "integer",
                    "minimum": 1,
                    "description": (
                        "Alone: the earlier version to put back exactly."
                        " read_artifact lists them."
                    ),
                },
                "changes": {
                    "type": "array",
                    "maxItems": MOST_CHANGES,
                    "items": _one_change(types),
                },
                "title": _text("A new title.", _MOST_TITLE_CHARS),
                "look": _look(),
            },
            "id",
            "version",
        ),
    )


# What can be done with a whole tab alone.
_ON_TABS = ("add_tab", "copy_tab", "name_tab")


def _one_change(types: Sequence[ArtifactType]) -> JsonObject:
    return _object(
        {
            "do": {
                "type": "string",
                "enum": ["replace", "write", "add", "remove", "move", *_ON_TABS],
                "description": (
                    "replace: put new in place of old, words that are there exactly"
                    " once. write: write a part anew as text; a heading stands for its"
                    " whole section, and no part for everything. add: put text after"
                    " or before a part, and after a heading is after its section."
                    " remove: take a part out, a heading with its section. move: put a"
                    " part after or before another. add_tab: put one more tab beside"
                    " what is there, with type, name and text; a tab can be of any"
                    " type. copy_tab: the tab in part once more. name_tab: give the"
                    " tab in part another name. remove and move take a tab too."
                ),
            },
            "part": _part("The part to change."),
            # Before the texts: a model writes the fields in this order, and
            # one that had written a place never went back to the text.
            "after": _part(
                "A part's id, first or last. With no place, what is new goes last."
            ),
            "before": _part("A part's id."),
            "type": {
                "type": "string",
                "enum": list(types),
                "description": "What a new tab holds.",
            },
            "name": _text("What stands on the tab.", LONGEST_NAME),
            "old": _text("The words now, copied exactly.", _MOST_TEXT_CHARS),
            "new": {
                "type": "string",
                "maxLength": _MOST_TEXT_CHARS,
                "description": "The words in their place. Empty takes them out.",
            },
            "text": _text(
                "The new text, written as in make. For a whiteboard or a sheet it is"
                " JSON.",
                _MOST_TEXT_CHARS,
            ),
        },
        "do",
    )


def _find() -> ToolSpec:
    return ToolSpec(
        name=FIND_ARTIFACTS,
        description=(
            "Find what was made earlier, such as documents, by words in the title or"
            " the text. With no words it gives the newest. Every word given must be"
            " there."
        ),
        arguments_schema=_object(
            {"words": _text("The words to look for.", _MOST_SEARCH_CHARS)}
        ),
    )


def _look() -> JsonObject:
    # The order is the one a person would describe a look in.
    color: JsonObject = {"type": "string", "description": "# and six hex digits."}
    # In points. Larger ones leave no room for the words, and a slide draws each
    # point twice as large.
    heading: JsonObject = {"type": "integer", "minimum": 6, "maximum": 120}
    text: JsonObject = {"type": "integer", "minimum": 6, "maximum": 48}
    fields: dict[str, JsonValue] = {
        "name": _text("What to call the look.", _MOST_TITLE_CHARS),
        "page": color,
        "text": color,
        "quiet": color,
        "accent": color,
        "heading_font": _text("A font's name.", 64),
        "text_font": _text("A font's name.", 64),
        "heading_size": heading,
        "text_size": text,
        "spacing": {"type": "string", "enum": ["tight", "normal", "airy"]},
        "corners": {"type": "integer", "minimum": 0, "maximum": 400},
    }
    look = dict(_object(fields))
    look["description"] = (
        "Colors, fonts and sizes in points, only when the user asks for them. What"
        " you leave out stays as it is. page is the background, quiet is small"
        " text, accent is links, charts and large numbers."
    )
    return look


def _id() -> JsonObject:
    return _text("Its id, a- and 12 letters or digits.", _MOST_ID_CHARS)


def _part(description: str) -> JsonObject:
    return _text(description, _MOST_ID_CHARS)


def _object(properties: Mapping[str, JsonValue], *required: str) -> JsonObject:
    schema: dict[str, JsonValue] = {
        "type": "object",
        "properties": dict(properties),
        "additionalProperties": False,
    }
    if required:
        schema["required"] = list(required)
    return schema


def _text(description: str, most: int) -> JsonObject:
    return {
        "type": "string",
        "minLength": 1,
        "maxLength": most,
        "description": description,
    }
