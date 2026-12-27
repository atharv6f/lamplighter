"""Which account a thing is in, by the ids that account's own answers held. Pure.

Only ids count, and only where a service writes its ids: a field of its
answer named for one. A mail can say anything in its text, so its text is
never searched. What a call held counts too, once the call worked.
"""

import json
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import cast

from lamplighter.core.accounts import Account, is_connector_name, server_of
from lamplighter.core.answered_calls import AnsweredCall
from lamplighter.ports import JsonObject, JsonValue

# Every Google account calls its own first calendar this.
_IN_EACH = frozenset({"primary"})


def accounts_holding(
    arguments: JsonObject, calls: Sequence[AnsweredCall], accounts: Sequence[Account]
) -> tuple[Account, ...]:
    """Give the accounts that hold every known thing the arguments name, or none.

    More than one says nothing of where the thing is, and so does none.
    """
    asked = set(_ids_of(arguments))
    if not asked:
        return ()
    held: dict[str, set[str]] = {each.id: set() for each in accounts}
    for call in calls:
        if not is_connector_name(call.name) or call.is_error:
            continue
        ids = held.get(server_of(call.name))
        if ids is not None:
            ids.update(_ids_of(call.arguments), _ids_of(_answer(call.text)))
    known = asked & set[str]().union(*held.values())
    if not known:
        return ()
    return tuple(each for each in accounts if known <= held[each.id])


def _answer(text: str) -> JsonValue:
    """Give what a service answered as JSON, or None when it is not JSON."""
    try:
        wrapped = cast(JsonValue, json.JSONDecoder().raw_decode(text)[0])
        inner = wrapped.get("outside_text") if isinstance(wrapped, dict) else None
        return cast(JsonValue, json.loads(inner)) if isinstance(inner, str) else None
    except (ValueError, RecursionError):
        return None


@dataclass(frozen=True, slots=True)
class _Field:
    name: str
    value: JsonValue


def _ids_of(value: JsonValue) -> Iterator[str]:
    """Give the ids in the fields named for one, and each `owner/name` of a repository.

    The walk keeps its own list of what is left, since an answer may nest
    deeper than Python calls can.
    """
    left = [_Field("", value)]
    while left:
        field = left.pop()
        match field.value:
            case dict() as table:
                owner, repo = table.get("owner"), table.get("repo")
                if isinstance(owner, str) and isinstance(repo, str):
                    yield f"{owner}/{repo}".casefold()
                left.extend(_Field(name, each) for name, each in table.items())
            case list() as items:
                left.extend(_Field(field.name, each) for each in items)
            case str() | int() as found if not isinstance(found, bool):
                text = str(found)
                if field.name == "full_name":
                    yield text.casefold()
                elif _names_an_id(field.name) and text and text not in _IN_EACH:
                    yield text
            case _:
                pass


def _names_an_id(field: str) -> bool:
    # `id`, `threadId`, `thread_id` and `messageIds`, and not `paid` or `valid`.
    return field in ("id", "ids") or field.endswith(
        ("Id", "Ids", "_id", "_ids", "ID", "IDs")
    )
