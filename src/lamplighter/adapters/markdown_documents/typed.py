"""Saves what you type into a document in the app, words and marks alike."""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field

from lamplighter.adapters.markdown_documents.reading import (
    CODE,
    HEADING,
    ITEM,
    PARAGRAPH,
    TABLE,
    read_parts,
    table_part,
)
from lamplighter.adapters.markdown_documents.runs import (
    Run,
    clean_runs,
    saved_runs,
    tidy,
    with_bare_line_ends,
)
from lamplighter.adapters.markdown_documents.writing import write_parts
from lamplighter.ports import (
    FIRST,
    AddPart,
    ArtifactAt,
    ArtifactEdit,
    ArtifactPart,
    JsonObject,
    JsonValue,
    NewPartId,
    PartDraft,
    TakeOutPart,
    Typed,
    TypedAway,
    TypedPart,
    TypedTick,
    TypedWords,
    Unreadable,
    WritePart,
)

# The marks that are left when not all of them can be written: links and code,
# and at last none.
_FEWER = (("code", "link"), ("link",), ())
_BOX = re.compile(r"^\[([ xX])\]([ \t]|$)")
_NOT_KEPT = Unreadable(("This can't be kept the way it was typed.",))


class DocumentTyping:
    """What turns typing in a document into edits. A TypedText."""

    def edits(
        self, at: ArtifactAt, typed: Sequence[Typed], new_id: NewPartId
    ) -> tuple[ArtifactEdit, ...] | Unreadable:
        """Give the edits: the words first, then the new parts, then those gone."""
        page = _Page(at, {part.part_id: part for part in at.parts}, new_id)
        for each in typed:
            if not page.take(each):
                return _NOT_KEPT
        return page.edits()


@dataclass(slots=True)
class _Page:
    """The document while the typing is worked out, one piece after another."""

    at: ArtifactAt
    parts: dict[str, ArtifactPart]
    new_id: NewPartId
    # What each written part says now.
    said: dict[str, PartDraft] = field(default_factory=dict[str, PartDraft])
    added: list[AddPart] = field(default_factory=list[AddPart])
    # The last part that was put after each one.
    last: dict[str, str] = field(default_factory=dict[str, str])
    gone: list[str] = field(default_factory=list[str])

    def take(self, typed: Typed) -> bool:
        """Take one piece of typing in. It gives False when it fits no part."""
        match typed:
            case TypedWords():
                return self._write(typed.part_id, self._worded(typed))
            case TypedTick():
                return self._write(typed.part_id, self._ticked(typed))
            case TypedPart():
                return self._add(typed)
            case TypedAway():
                self.gone.append(typed.part_id)
                return typed.part_id in self.parts

    def edits(self) -> tuple[ArtifactEdit, ...]:
        """Give what is to be saved."""
        version = self.at.version
        written = [
            WritePart(part_id, version, draft.body, draft.words)
            for part_id, draft in self.said.items()
            if draft.body != self.parts[part_id].body and part_id not in self.gone
        ]
        gone = [TakeOutPart(part_id, version) for part_id in dict.fromkeys(self.gone)]
        return (*written, *self.added, *gone)

    def _body(self, part_id: str) -> JsonObject:
        draft = self.said.get(part_id)
        return self.parts[part_id].body if draft is None else draft.body

    def _write(self, part_id: str, draft: PartDraft | None) -> bool:
        if draft is None:
            return False
        self.said[part_id] = draft
        return True

    def _worded(self, typed: TypedWords) -> PartDraft | None:
        part = self.parts.get(typed.part_id)
        if part is None:
            return None
        runs = clean_runs(typed.runs)
        body = self._body(typed.part_id)
        if part.kind == TABLE and typed.cell is not None:
            return _with_cell(part, body, typed.cell, runs)
        if part.kind == CODE:
            text = "".join(str(run["text"]) for run in typed.runs)
            return PartDraft(CODE, {**body, "text": text}, text)
        if "runs" not in body or typed.cell is not None:
            return None
        return _as_read(part.kind, {**body, "runs": [*runs]}, part.settings)

    def _ticked(self, typed: TypedTick) -> PartDraft | None:
        part = self.parts.get(typed.part_id)
        if part is None or "done" not in part.body:
            return None
        body = {**self._body(typed.part_id), "done": typed.done}
        return _as_read(part.kind, body, part.settings)

    def _add(self, typed: TypedPart) -> bool:
        if typed.after is not None and typed.after not in self.parts:
            return False
        draft = self._new(typed)
        if draft is None:
            return False
        after = FIRST if typed.after is None else typed.after
        part_id = self.new_id()
        self.added.append(
            AddPart(
                part_id=part_id,
                kind=draft.kind,
                parent=None,
                after=self.last.get(after, after),
                body=draft.body,
                words=draft.words,
                settings=draft.settings,
            )
        )
        self.last[after] = part_id
        return True

    def _new(self, typed: TypedPart) -> PartDraft | None:
        runs = clean_runs(typed.runs)
        like = None if typed.like is None else self.parts.get(typed.like)
        if like is None or "runs" not in like.body:
            return _as_read(PARAGRAPH, {"runs": [*runs]}, {})
        body: JsonObject = {**like.body, "runs": [*runs]}
        if "done" in body:
            body = {**body, "done": False}
        # A list goes on counting. Only its first item says where it starts.
        settings = {
            key: value for key, value in like.settings.items() if key != "start"
        }
        return _as_read(like.kind, body, settings)


def _with_cell(
    part: ArtifactPart, body: JsonObject, cell: tuple[int, int], runs: list[Run]
) -> PartDraft | None:
    names = _list(body["columns"])
    rows = [_list(row) for row in _list(body["rows"])]
    lines = [names, *rows]
    row, column = cell
    if not (0 <= row < len(lines) and 0 <= column < len(lines[row])):
        return None
    # Marks that can't be written are left out in this cell alone.
    text = _as_read(PARAGRAPH, {"runs": [*runs]}, {}) if runs else None
    lines[row][column] = [*runs] if text is None else text.body["runs"]
    table = table_part(names, list(rows), _list(part.settings["align"]))
    return _as_read(TABLE, table.body, part.settings)


def _list(value: JsonValue) -> list[JsonValue]:
    return list(value) if isinstance(value, list | tuple) else []


def _as_read(kind: str, body: JsonObject, settings: JsonObject) -> PartDraft | None:
    """Give the part as reading its own text makes it, or None when it makes others.

    So what is typed can never be saved in a form that a model's next change
    would read as something else.
    """
    shown = {**settings, "depth": 0} if kind == ITEM else settings
    for runs in _writable(kind, body):
        asked = {**body, **runs}
        part = ArtifactPart("p-000000000000", kind, None, "", shown, asked, 1, 1)
        read = read_parts(write_parts([part])[0])
        if isinstance(read, Unreadable) or len(read) != 1 or read[0].kind != kind:
            continue
        if read[0].body == asked:
            return PartDraft(kind, asked, read[0].words, settings=settings)
    return None


def _writable(kind: str, body: JsonObject) -> Iterator[JsonObject]:
    """Give the words as they were typed, and then with fewer marks on them.

    Markdown can't put every mark everywhere: "see**(a)**" isn't bold. The
    words matter more than the marks on them, so those go first.
    """
    if kind == TABLE:
        yield {}
        for kept in _FEWER:
            columns = [_with_marks(cell, kept) for cell in _list(body["columns"])]
            rows = [
                [_with_marks(cell, kept) for cell in _list(row)]
                for row in _list(body["rows"])
            ]
            yield {"columns": columns, "rows": rows}
        return
    typed = [_one_line(kind, run) for run in saved_runs(body["runs"])]
    if typed:
        # No text starts or ends with a space of any kind.
        typed[0]["text"] = str(typed[0]["text"]).lstrip()
        typed[-1]["text"] = str(typed[-1]["text"]).rstrip()
        if kind == ITEM:
            # In a list this would be read as a box to tick. The sign after it
            # has no width.
            typed[0]["text"] = _BOX.sub("[\\1]\u200b\\2", str(typed[0]["text"]))
    yield {"runs": [*tidy(typed)]}
    for kept in _FEWER:
        yield {"runs": _with_marks([*typed], kept)}


def _one_line(kind: str, run: Run) -> Run:
    # A heading has no second line, and neither have words of code in a text.
    if kind == HEADING or "code" in run:
        return {**run, "text": str(run["text"]).replace("\n", " ")}
    return run


def _with_marks(runs: JsonValue, kept: tuple[str, ...]) -> list[JsonValue]:
    fewer: list[Run] = [
        {name: run[name] for name in ("text", *kept) if name in run}
        for run in saved_runs(runs)
    ]
    # Two runs that are one now may have a space beside a line end.
    return [*tidy([with_bare_line_ends(run) for run in tidy(fewer)])]
