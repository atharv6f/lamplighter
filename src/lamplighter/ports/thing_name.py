"""The one name every saved thing has, and its text, which is a link."""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Literal

from lamplighter.ports.value_rules import (
    is_account_id,
    is_artifact_id,
    is_comment_id,
    is_id,
    is_item_id,
    is_job_id,
    is_part_id,
    is_skill_name,
)

type ThingKind = Literal[
    "chat", "job", "fact", "skill", "folder", "account", "artifact", "comment"
]

# Each kind, and the rule its ids keep. A job's run is a chat, so it has no
# kind of its own.
_ID_RULES: Mapping[ThingKind, Callable[[str], bool]] = {
    "chat": is_id,
    "job": is_job_id,
    "fact": is_item_id,
    "skill": is_skill_name,
    "folder": is_id,
    "account": is_account_id,
    "artifact": is_artifact_id,
    "comment": is_comment_id,
}
THING_KINDS: tuple[ThingKind, ...] = tuple(_ID_RULES)
_KIND_OF_WORD: Mapping[str, ThingKind] = {kind: kind for kind in THING_KINDS}

# A chat's part is the number of one of its events, and its `at` the number
# of its last event at some moment. Both count from 1. The last event a chat
# can hold is far below 18 digits, and the limit keeps a link short enough
# to read as a number.
_NUMBER = re.compile(r"[1-9][0-9]{0,17}")
_KINDS_WITH_VERSIONS: frozenset[ThingKind] = frozenset({"chat", "artifact"})
_LINK = re.compile(
    r"lamplighter://([a-z]+)/([A-Za-z0-9_-]+)(?:/([a-z0-9.-]+))?(?:\?at=([0-9]+))?"
)


@dataclass(frozen=True, slots=True)
class ThingName:
    """A kind and an id, with a part of the thing and a version of it if given.

    The id is the thing's own and never its title, so a new title breaks no
    name. Only a chat and an artifact have parts and versions. A chat's
    `part` is the number of one of its events, in the chat's own count, and
    `at` the number of the last event it had when the name was made. The log
    only grows, so `at` names one exact text. An artifact's `part` is a
    part's id, or a row's and a column's with a dot between for one cell,
    and `at` is its version. A name that breaks its kind's rule can't be
    made.
    """

    kind: ThingKind
    id: str
    part: str | None = None
    at: int | None = None

    def __post_init__(self) -> None:
        """Refuse a name that `read_thing_link` would not give."""
        if not _fits(self.kind, self.id, self.part, self.at):
            raise ValueError(f"no {self.kind} has this name")


def thing_name(kind: ThingKind, thing_id: str) -> ThingName | None:
    """Give the name of a whole thing, or None for an id no thing of the kind has."""
    return ThingName(kind, thing_id) if _ID_RULES[kind](thing_id) else None


def thing_link(name: ThingName) -> str:
    """Give the one text of a name: `lamplighter://<kind>/<id>/<part>?at=<version>`."""
    part = "" if name.part is None else f"/{name.part}"
    at = "" if name.at is None else f"?at={name.at}"
    return f"lamplighter://{name.kind}/{name.id}{part}{at}"


def read_thing_link(text: str) -> ThingName | None:
    """Give the name a link holds, or None for any text `thing_link` never gives.

    Nothing is mended: no capital in the kind, no escape, no slash at the
    end. So a thing has one link, and two links are the same only when their
    texts are.
    """
    found = _LINK.fullmatch(text)
    if found is None:
        return None
    word, thing_id, part, at = found.groups()
    kind = _KIND_OF_WORD.get(word)
    if kind is None or (at is not None and _NUMBER.fullmatch(at) is None):
        return None
    version = None if at is None else int(at)
    if not _fits(kind, thing_id, part, version):
        return None
    return ThingName(kind, thing_id, part, version)


def _fits(kind: ThingKind, thing_id: str, part: str | None, at: int | None) -> bool:
    if not _ID_RULES[kind](thing_id):
        return False
    if part is not None and not _is_part(kind, part):
        return False
    return at is None or (
        kind in _KINDS_WITH_VERSIONS and _NUMBER.fullmatch(str(at)) is not None
    )


def _is_part(kind: ThingKind, part: str) -> bool:
    if kind == "chat":
        return _NUMBER.fullmatch(part) is not None
    row, dot, column = part.partition(".")
    return kind == "artifact" and is_part_id(row) and (not dot or is_part_id(column))
