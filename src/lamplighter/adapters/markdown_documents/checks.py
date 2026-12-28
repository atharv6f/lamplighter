"""Looks for what code can tell is wrong in a document."""

import re
from collections.abc import Iterator, Sequence
from typing import cast

from lamplighter.adapters.markdown_documents.charts import BrokenChart, read_chart
from lamplighter.adapters.markdown_documents.diagrams import read_diagram
from lamplighter.adapters.markdown_documents.reading import (
    CHART,
    CODE,
    DIAGRAM,
    TABLE,
)
from lamplighter.adapters.markdown_documents.runs import plain, saved_runs
from lamplighter.ports import ArtifactPart, JsonValue, Unreadable

# A corner of a box, the tip of an arrow or an arrow of letters. The lines of a list
# of folders are none of these.
_SIGNS = re.compile(r"[┌┐╔╗╭╮▲▼↑↓→←]|\+-{2,}|-{1,}>|<-{2,}")
_FEWEST_SIGNS = 2
_WRITTEN_PLAIN = ("", "text", "txt", "plain", "plaintext", "ascii")
# The form stands in the fault itself: a model that hadn't read it left the drawing
# as it was, when it was told where to read it.
_AS_DIAGRAM = (
    "The reader can't follow it. Write the same boxes and arrows in its place, as a"
    ' block that code draws: ```diagram, then on the next line {"way": "right",'
    ' "boxes": [{"id": "b1", "text": "..."}, {"id": "b2", "text": "...?", "shape":'
    ' "question"}], "arrows": [{"from": "b1", "to": "b2", "text": "..."}]}, then ```.'
)


def part_faults(parts: Sequence[ArtifactPart]) -> Iterator[str]:
    """Give a sentence for each thing that is wrong, with the id of its part."""
    for part in parts:
        if part.kind == TABLE:
            yield from (f"The table {part.part_id}: {each}" for each in _table(part))
        elif "broken" in part.body:
            for each in _problems(part.kind, str(part.body["broken"])):
                yield f"The {part.kind} {part.part_id} can't be drawn. {each}"
        elif part.kind == CODE and (drawn := _drawing(part)):
            yield f"The code block {part.part_id} is a drawing {drawn}. {_AS_DIAGRAM}"


def _drawing(part: ArtifactPart) -> str | None:
    """Say what a code block is drawn with, or None when it is no drawing."""
    language = str(part.body.get("language", "")).lower()
    if language == "mermaid":
        return "in Mermaid"
    signs = _SIGNS.findall(str(part.body["text"]))
    if language in _WRITTEN_PLAIN and len(signs) >= _FEWEST_SIGNS:
        return "made of signs"
    return None


def _problems(kind: str, broken: str) -> tuple[str, ...]:
    if kind == CHART:
        chart = read_chart(broken)
        return chart.problems if isinstance(chart, BrokenChart) else ()
    assert kind == DIAGRAM, "nothing else is saved broken"
    diagram = read_diagram(broken)
    return diagram.problems if isinstance(diagram, Unreadable) else ()


def _table(part: ArtifactPart) -> Iterator[str]:
    columns = cast(Sequence[JsonValue], part.body["columns"])
    names = [plain(saved_runs(each)) for each in columns]
    rows = [
        [plain(saved_runs(cell)) for cell in cast(Sequence[JsonValue], row)]
        for row in cast(Sequence[JsonValue], part.body["rows"])
    ]
    # The first column may have no name: it often holds the rows' own names.
    for at, name in enumerate(names[1:], start=1):
        full = next((row for row in rows if row[at].strip()), None)
        if not name.strip() and full is not None:
            yield (
                f'the row "{full[0]}" has more places than there are columns with a'
                f' name. "{full[at]}" stands in column {at + 1}, which has none.'
            )
    for row in rows:
        if row[0].strip() and len(row) > 1 and not any(map(str.strip, row[1:])):
            yield f'the row "{row[0]}" is empty but for its first place.'
