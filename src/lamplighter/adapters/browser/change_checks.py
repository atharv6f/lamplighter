"""The checks a press or a typing must pass on the page before it is sent.

A press runs only on the page, the part, the row and the typed fields
that your yes was for. Each check here reads a fresh snapshot, and gives
what failed in words, or None when the change may go on.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass

from lamplighter.adapters.browser.snapshot import (
    FIELD_ROLES,
    Snapshot,
    field_value,
    within,
)
from lamplighter.ports import JsonObject, JsonValue


@dataclass(frozen=True, slots=True)
class Typed:
    """What was typed into a field: the field's name then, and the text."""

    field: str
    text: str


def type_mismatch(snapshot: Snapshot, ref: str, field: str) -> str | None:
    """Give why text may not be typed at a ref, or None when it may.

    The part must be a field you type into, named exactly `field`. A field
    with no name is refused, because a question could not say which it is.
    """
    part = snapshot.part(ref)
    if part is None or part.role not in FIELD_ROLES or not field or part.name != field:
        return f'{ref} is not a field named "{field}" that you can type into.'
    return None


def address_mismatch(snapshot: Snapshot, page: str) -> str | None:
    """Give why the page is not the one a change names, or None when it is."""
    if snapshot.address != page:
        return f"the page is {snapshot.address}, not {page}"
    return None


def press_mismatch(
    snapshot: Snapshot, typed: Mapping[str, Typed], arguments: Mapping[str, JsonValue]
) -> str | None:
    """Give the first check a press fails on the page, in words, or None.

    The checks go in this order: the page's address, the part and its
    name, that it is not a field, its row's first text, that no other
    part looks the same, that `fields` names exactly the typed fields, and
    that each typed field still shows its text. `arguments` are a press's,
    checked for their types already.
    """
    ref = str(arguments["ref"])
    element = str(arguments["element"])
    failed = address_mismatch(snapshot, str(arguments["page"]))
    if failed is not None:
        return failed
    part = snapshot.part(ref)
    if part is None:
        return f"there is no {ref} on the page"
    if not element or part.name != element:
        return f'{ref} is a {part.role} named "{part.name}", not "{element}"'
    if part.role in FIELD_ROLES:
        return f"{ref} is a field, which is typed into and not pressed"
    row_text = within(snapshot, ref)
    if row_text != arguments["within"]:
        return f'{ref} is within "{row_text}", not "{arguments["within"]}"'
    if _looks_twice(snapshot, ref):
        return (
            f'the page holds more than one {part.role} "{part.name}" within'
            f' "{row_text}", so the question could not say which one is pressed'
        )
    return _fields_mismatch(snapshot, typed, arguments["fields"])


def page_values(snapshot: Snapshot, typed: Mapping[str, Typed], ref: str) -> str:
    """Give, as JSON with sorted keys, what the page now holds for a press at a ref.

    `element` and `within` are null when the page no longer holds the ref.
    `fields` names each typed field as the page now shows it, with `field`
    and `text` null for one the page no longer holds.
    """
    part = snapshot.part(ref)
    values: JsonObject = {
        "element": None if part is None else part.name,
        "fields": [_field_now(snapshot, field) for field in sorted(typed)],
        "page": snapshot.address,
        "ref": ref,
        "within": None if part is None else within(snapshot, ref),
    }
    return json.dumps(values, sort_keys=True, ensure_ascii=False)


def _field_now(snapshot: Snapshot, ref: str) -> JsonValue:
    part = snapshot.part(ref)
    if part is None:
        return {"field": None, "ref": ref, "text": None}
    return {"field": part.name, "ref": ref, "text": field_value(snapshot, ref)}


def typed_list(typed: Mapping[str, Typed]) -> list[JsonValue]:
    """Give the typed fields as a press names them, in the order of their refs."""
    return [
        {"field": entry.field, "ref": ref, "text": entry.text}
        for ref, entry in sorted(typed.items())
    ]


def still_on_page(snapshot: Snapshot, typed: Mapping[str, Typed]) -> dict[str, Typed]:
    """Give the typed fields whose refs the snapshot still holds.

    Refs are bound to one document, so a field of a page that is gone is
    dropped, and one that a script's change of address left is kept.
    """
    refs = snapshot.refs()
    return {ref: entry for ref, entry in typed.items() if ref in refs}


def _looks_twice(snapshot: Snapshot, ref: str) -> bool:
    part = snapshot.part(ref)
    if part is None:
        return False
    row_text = within(snapshot, ref)
    return any(
        line.ref is not None
        and line.ref != ref
        and line.role == part.role
        and line.name == part.name
        and within(snapshot, line.ref) == row_text
        for line in snapshot.lines
    )


def _fields_mismatch(
    snapshot: Snapshot, typed: Mapping[str, Typed], fields: JsonValue
) -> str | None:
    # Compared whole and in the order of their refs, so a field left out,
    # one named twice or one with another key all fail alike.
    if not isinstance(fields, list) or sorted(fields, key=_by_ref) != typed_list(typed):
        return "fields does not hold exactly the fields typed on this page"
    for ref, entry in sorted(typed.items()):
        part = snapshot.part(ref)
        if part is None or part.name != entry.field:
            return f'the field "{entry.field}" at {ref} is gone from the page'
        if field_value(snapshot, ref) != entry.text:
            return f'the field "{entry.field}" at {ref} no longer holds what was typed'
    return None


def _by_ref(record: JsonValue) -> str:
    # Any shape sorts, so a malformed list fails the compare, not the sort.
    return str(record.get("ref")) if isinstance(record, dict) else ""
