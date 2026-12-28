"""Looks for what code can tell is wrong in a document."""

from collections.abc import Iterator, Sequence
from typing import cast

from lamplighter.adapters.markdown_documents.charts import BrokenChart, read_chart
from lamplighter.adapters.markdown_documents.reading import CHART, TABLE
from lamplighter.adapters.markdown_documents.runs import plain, saved_runs
from lamplighter.ports import ArtifactPart, JsonValue


def part_faults(parts: Sequence[ArtifactPart]) -> Iterator[str]:
    """Give a sentence for each thing that is wrong, with the id of its part."""
    for part in parts:
        if part.kind == TABLE:
            yield from (f"The table {part.part_id}: {each}" for each in _table(part))
        elif part.kind == CHART and "broken" in part.body:
            chart = read_chart(str(part.body["broken"]))
            if isinstance(chart, BrokenChart):
                for each in chart.problems:
                    yield f"The chart {part.part_id} can't be drawn. {each}"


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
