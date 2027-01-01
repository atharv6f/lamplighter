"""Finds what was changed in a file of a document that went out, and takes it in.

A file goes out, is worked on in another app, and comes back. It is compared with
the file as it went out, and never with the document as it is now, so a change
you made here meanwhile is not taken for one made there. Pure.
"""

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import groupby
from typing import Any, Literal, cast

from lamplighter.core.part_matching import Sample, matches, out_of_order
from lamplighter.ports import (
    FIRST,
    AddPart,
    ArtifactAt,
    ArtifactEdit,
    ArtifactPart,
    JsonObject,
    MovePart,
    NewPartId,
    PartDraft,
    ShapePart,
    TakeOutPart,
    WritePart,
)

type ChangeSort = Literal["changed", "added", "removed", "moved"]

# What a Word file shows and doesn't give back. Its title does come back, as a
# plain paragraph.
_ONLY_SHOWN = ("chart", "diagram")
# Kinds that other apps give back as a plain paragraph, since they are a style of
# ours. So a plain one in their place is no change of kind.
_OURS_ALONE = ("note", "quote", "code")
# Their style sets the letters, and some apps then say so on each word.
_STYLED = (*_OURS_ALONE, "heading")
_MARKS = ("bold", "italic", "strike", "link")
_SPACES = re.compile(r"[^\S\n]+")


@dataclass(frozen=True, slots=True)
class FilePart:
    """A part of a file, and the part of the document it is, or None for none."""

    draft: PartDraft
    part_id: str | None


@dataclass(frozen=True, slots=True)
class ReturnedChange:
    """One change made in the file.

    `old` is what the document says there now and `new` what the file says. Of a
    table they hold only the rows that differ. `both` says that the same part was
    changed in the document too since the file went out, so taking the change in
    would undo that one.
    """

    change_id: str
    sort: ChangeSort
    old: str
    new: str
    both: bool
    # The place of the part in the file that came back. None for a removed one.
    at: int | None
    part_id: str | None
    moved: bool = False


@dataclass(frozen=True, slots=True)
class Returned:
    """What came back: the changes, in the order of the file, and its parts.

    `shown_only` says that the title of a chart or a diagram was changed, or the
    whole of it taken out, which stays in the file.
    """

    changes: tuple[ReturnedChange, ...]
    parts: tuple[FilePart, ...]
    shown_only: bool = False


def returned_changes(
    went: Sequence[FilePart],
    came: Sequence[tuple[PartDraft, str | None]],
    then: ArtifactAt,
    now: ArtifactAt,
) -> Returned:
    """Compare the file that came back with the one that went out.

    `came` holds each part with the id its hidden mark names, if it has one.
    `then` is the document as it was when the file went out.
    """
    return _Comparing(went, came, then, now).returned()


class _Comparing:
    def __init__(
        self,
        went: Sequence[FilePart],
        came: Sequence[tuple[PartDraft, str | None]],
        then: ArtifactAt,
        now: ArtifactAt,
    ) -> None:
        self._went, self._came = went, came
        self._then = {part.part_id: part for part in then.parts}
        self._now = {part.part_id: part for part in now.parts}
        old = [_sample(each.draft, each.part_id) for each in went]
        self._found = matches(old, [_sample(*each) for each in came])
        self._moved = out_of_order(self._found)
        self._shown_only = False

    def returned(self) -> Returned:
        changes = [each for at in range(len(self._came)) for each in self._at(at)]
        gone = set(range(len(self._went))) - set(self._found)
        changes += [each for at in sorted(gone) for each in self._removed(at)]
        parts = [
            FilePart(draft, None if old is None else self._went[old].part_id)
            for (draft, _), old in zip(self._came, self._found, strict=True)
        ]
        return Returned(tuple(changes), tuple(parts), self._shown_only)

    def _at(self, at: int) -> list[ReturnedChange]:
        """Give what happened to one part of the file that came back."""
        draft, place = self._came[at][0], self._found[at]
        if place is None:
            return [
                ReturnedChange(f"new-{at}", "added", "", draft.words, False, at, None)
            ]
        old = self._went[place]
        if old.part_id is None:
            # You left it out when the file came back before. Changed again, it is
            # as new as it was.
            same = _same(old.draft, draft)
            return (
                []
                if same
                else [
                    ReturnedChange(
                        f"new-{at}", "added", "", draft.words, False, at, None
                    )
                ]
            )
        if self._is_only_shown(old.part_id):
            self._shown_only |= not _same(old.draft, draft)
            return []
        part = self._now.get(old.part_id)
        moved = at in self._moved
        if _same(old.draft, draft):
            if not moved or part is None:
                return []
            return [
                ReturnedChange(
                    old.part_id, "moved", "", draft.words, False, at, old.part_id, moved
                )
            ]
        if part is None:
            # It was taken out here meanwhile, and written on there.
            return [
                ReturnedChange(f"new-{at}", "added", "", draft.words, True, at, None)
            ]
        here = PartDraft(part.kind, part.body, words_of(part), settings=part.settings)
        if _same(here, draft):
            return []
        before, after = _said(here, draft)
        both = self._changed_here(old.part_id)
        return [
            ReturnedChange(
                old.part_id, "changed", before, after, both, at, old.part_id, moved
            )
        ]

    def _removed(self, place: int) -> list[ReturnedChange]:
        part_id = self._went[place].part_id
        part = None if part_id is None else self._now.get(part_id)
        if part_id is None or part is None:
            return []
        if self._is_only_shown(part_id):
            self._shown_only = True
            return []
        both = self._changed_here(part_id)
        return [
            ReturnedChange(part_id, "removed", words_of(part), "", both, None, part_id)
        ]

    def _is_only_shown(self, part_id: str) -> bool:
        part = self._then.get(part_id) or self._now.get(part_id)
        return part is not None and part.kind in _ONLY_SHOWN

    def _changed_here(self, part_id: str) -> bool:
        then, now = self._then.get(part_id), self._now[part_id]
        return then is None or (then.body, then.settings, then.kind) != (
            now.body,
            now.settings,
            now.kind,
        )


# --- whether two parts say the same


def _sample(draft: PartDraft, mark: str | None) -> Sample:
    sort = draft.kind if draft.kind in ("table", "rule") else "words"
    return Sample(sort, _tidy(draft.words), mark)


def _same(old: PartDraft, new: PartDraft) -> bool:
    """Say whether two parts say the same, as far as other apps keep it."""
    if not _same_kind(old, new):
        return False
    if "table" in (old.kind, new.kind):
        return [_row(row) for row in _rows(old)] == [_row(row) for row in _rows(new)]
    styled = old.kind in _STYLED or new.kind in _STYLED
    return _marked(_runs(old), styled) == _marked(_runs(new), styled)


def _same_kind(old: PartDraft, new: PartDraft) -> bool:
    if old.kind in _OURS_ALONE and new.kind in ("paragraph", *_OURS_ALONE):
        return True
    if old.kind != new.kind:
        return False
    if old.kind == "heading":
        return old.settings.get("level") == new.settings.get("level")
    if old.kind != "item":
        return True
    mark = old.settings.get("mark")
    if mark == "box":
        # A box is a sign before the words in a file, with a depth by eye.
        same_done = (old.body.get("done") is True) == (new.body.get("done") is True)
        return new.settings.get("mark") == "box" and same_done
    depths = (each.settings.get("depth", 0) for each in (old, new))
    return mark == new.settings.get("mark") and len(set(depths)) == 1


def _marked(runs: Sequence[JsonObject], styled: bool) -> list[tuple[str, object]]:
    """Give the words with their marks, each mark in one piece."""
    marks = ("link",) if styled else _MARKS
    pieces = [
        (
            _tidy(str(run["text"])),
            tuple((name, run[name]) for name in marks if run.get(name)),
        )
        for run in runs
    ]
    joined = (
        ("".join(text for text, _ in group), mark)
        for mark, group in groupby(pieces, key=lambda piece: piece[1])
    )
    return [(text.strip(), mark) for text, mark in joined if text.strip()]


def _row(cells: Sequence[Sequence[JsonObject]]) -> list[str]:
    return [_plain(cell) for cell in cells]


def _tidy(text: str) -> str:
    """Give the words without what an app sets anew: spaces, and how a sign is made."""
    return _SPACES.sub(" ", unicodedata.normalize("NFC", text)).strip(" ")


# --- the words of a part


def words_of(part: ArtifactPart) -> str:
    """Give the plain words of a part of a document."""
    return _words(PartDraft(part.kind, part.body))


def _runs(draft: PartDraft) -> Sequence[JsonObject]:
    if "text" in draft.body:
        return ({"text": draft.body["text"]},)
    return cast(Sequence[JsonObject], draft.body.get("runs", ()))


def _rows(draft: PartDraft) -> list[list[Sequence[JsonObject]]]:
    """Give the rows of a table, its first one the names of the columns."""
    body = cast(Mapping[str, Any], draft.body)
    return [body["columns"], *body["rows"]] if "columns" in body else []


def _plain(runs: Sequence[JsonObject]) -> str:
    return _tidy("".join(str(run["text"]) for run in runs))


def _line(cells: Sequence[Sequence[JsonObject]]) -> str:
    return " | ".join(map(_plain, cells))


def _said(old: PartDraft, new: PartDraft) -> tuple[str, str]:
    """Give the words of both. Of two tables, only the rows that differ."""
    if old.kind != "table" or new.kind != "table":
        return _words(old), _words(new)
    before, after = ([*map(_line, _rows(each))] for each in (old, new))
    return (
        "\n".join(row for row in before if row not in after),
        "\n".join(row for row in after if row not in before),
    )


def _words(draft: PartDraft) -> str:
    if draft.kind == "table":
        return "\n".join(map(_line, _rows(draft)))
    return "".join(str(run["text"]) for run in _runs(draft))


# --- taking changes in


@dataclass(frozen=True, slots=True)
class Taken:
    """The edits that take changes in, and the file's parts as they then are."""

    edits: tuple[ArtifactEdit, ...]
    parts: tuple[FilePart, ...]


def taken_in(
    returned: Returned, chosen: frozenset[str], now: ArtifactAt, new_id: NewPartId
) -> Taken:
    """Give the edits for the changes you chose. The others are let go."""
    by_place = {each.at: each for each in returned.changes if each.at is not None}
    here = {part.part_id: part for part in now.parts}
    parts = [*returned.parts]
    edits: list[ArtifactEdit] = []
    after = FIRST
    for at, each in enumerate(returned.parts):
        change = by_place.get(at)
        if change is not None and change.change_id in chosen:
            part_id = _take(edits, change, each.draft, here, now.version, after, new_id)
            parts[at] = FilePart(each.draft, part_id)
        part_id = parts[at].part_id
        if change is not None and change.moved and change.change_id not in chosen:
            # It stays where it is here, so nothing new goes after it.
            continue
        if part_id is not None and (part_id in here or part_id != each.part_id):
            after = part_id
    edits += [
        TakeOutPart(each.part_id, now.version)
        for each in returned.changes
        if each.sort == "removed" and each.part_id and each.change_id in chosen
    ]
    return Taken(tuple(edits), tuple(parts))


def _take(
    edits: list[ArtifactEdit],
    change: ReturnedChange,
    draft: PartDraft,
    here: Mapping[str, ArtifactPart],
    version: int,
    after: str,
    new_id: NewPartId,
) -> str:
    """Add the edits of one change, and give the id its part then has."""
    part = None if change.part_id is None else here.get(change.part_id)
    if part is None:
        return _add(edits, draft, after, new_id)
    if change.sort == "changed" and part.kind != _kind_after(part, draft):
        # A part keeps its kind for good, so another takes its place.
        edits.append(TakeOutPart(part.part_id, version))
        return _add(edits, draft, after, new_id)
    if change.sort == "changed":
        edits.append(WritePart(part.part_id, version, _body(part, draft), draft.words))
        settings = _settings(part, draft)
        if settings != part.settings:
            edits.append(ShapePart(part.part_id, version, part.name, settings))
    if change.moved:
        edits.append(MovePart(part.part_id, version, None, after))
    return part.part_id


def _add(
    edits: list[ArtifactEdit], draft: PartDraft, after: str, new_id: NewPartId
) -> str:
    part_id = new_id()
    edits.append(
        AddPart(
            part_id,
            draft.kind,
            None,
            after,
            draft.body,
            draft.words,
            settings=draft.settings,
        )
    )
    return part_id


def _kind_after(part: ArtifactPart, draft: PartDraft) -> str:
    lost = part.kind in _OURS_ALONE and draft.kind == "paragraph"
    return part.kind if lost else draft.kind


def _body(part: ArtifactPart, draft: PartDraft) -> JsonObject:
    if part.kind == "code":
        return {**part.body, "text": _words(draft)}
    return draft.body


def _settings(part: ArtifactPart, draft: PartDraft) -> JsonObject:
    if part.kind == draft.kind:
        return {**part.settings, **draft.settings}
    return part.settings
