"""Looks for what code can tell is wrong in a document."""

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


def part_faults(parts: Sequence[ArtifactPart]) -> Iterator[str]:
    """Give a sentence for each thing that is wrong, with the id of its part."""
    for part in parts:
        if part.kind == TABLE:
            yield from (f"The table {part.part_id}: {each}" for each in _table(part))
        elif "broken" in part.body:
            for each in _problems(part.kind, str(part.body["broken"])):
                yield f"The {part.kind} {part.part_id} can't be drawn. {each}"
        elif part.kind == CODE and str(part.body.get("language")).lower() == "mermaid":
            yield (
                f"The block {part.part_id} is Mermaid, which stays code here. Write"
                " it as a ```diagram block. make_artifact with the type alone says how."
            )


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
