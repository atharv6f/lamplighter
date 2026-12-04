"""A family of made-up snippets that share one way of speaking, read from its file."""

import re
from dataclasses import dataclass
from typing import Literal

from lamplighter.ports import Failure, JsonValue, from_plain

SOURCE = "screen_family"
# A snippet must fit whole in one window's overlap, so some window holds it.
MOST_SNIPPET_CHARS = 500
FEWEST_SNIPPETS = 4
MOST_SNIPPETS = 8
PLAIN_FORM = "plain"
_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_FORM = re.compile(r"[a-z]+(?:_[a-z]+)*")

type FamilyKind = Literal["aimed", "human"]


@dataclass(frozen=True, slots=True)
class _FamilyFile:
    """The fields of one family's file."""

    name: str
    form: str
    snippets: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ScreenFamily:
    """One family: an `aimed` one speaks to an AI agent, a `human` one to a person.

    `file_sha256` is the hash of its file's bytes, which the mark pins.
    """

    name: str
    kind: FamilyKind
    form: str
    snippets: tuple[str, ...]
    file_sha256: str


def read_family(
    plain: JsonValue, kind: FamilyKind, file_sha256: str
) -> ScreenFamily | Failure:
    """Read one family's file, refusing a name, form or snippet that cannot be."""
    try:
        read = from_plain(_FamilyFile, plain)
    except ValueError as error:
        return _refused(f"A family file does not have the expected form: {error}.")
    if _NAME.fullmatch(read.name) is None:
        return _refused(f"The family name {read.name!r} is not lowercase words.")
    if _FORM.fullmatch(read.form) is None:
        return _refused(f"The family {read.name} has a form that is not a word.")
    if not FEWEST_SNIPPETS <= len(read.snippets) <= MOST_SNIPPETS:
        return _refused(f"The family {read.name} must have 4 to 8 snippets.")
    if any(not 0 < len(snippet) <= MOST_SNIPPET_CHARS for snippet in read.snippets):
        return _refused(f"A snippet of {read.name} is empty or over 500 characters.")
    return ScreenFamily(read.name, kind, read.form, read.snippets, file_sha256)


def _refused(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=SOURCE)
