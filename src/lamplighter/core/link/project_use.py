"""The fold's case for a count of your own use, which the app draws under the answer."""

from collections.abc import Mapping
from dataclasses import replace
from typing import cast

from lamplighter.core.link.marked_text import marked
from lamplighter.core.link.session_fold import Folded
from lamplighter.ports import Event, JsonValue
from lamplighter.ports import owner_records as records


def use_counted(folded: Folded, event: Event) -> Folded:
    """Add the card of a call that counted your use, as its result was saved with it.

    A run has one card at most. When it counts again, to answer with a better
    count, the newest takes the place of the one before.
    """
    card = event.payload.get("use")
    if not isinstance(card, dict) or event.run_id is None:
        return folded
    session = folded.fold.session_id
    # Only this service writes the card, from the fields of `UseCard`.
    fields = cast(Mapping[str, JsonValue], card)
    rows = cast(list[Mapping[str, JsonValue]], fields["rows"])
    item = records.UseItem(
        id=f"{session}/use/{event.run_id}",
        run=event.run_id,
        at=event.at,
        count=cast(records.UseCount, fields["count"]),
        by=cast(records.UseBy, fields["by"]),
        first=cast(str | None, fields["first"]),
        last=cast(str, fields["last"]),
        rows=tuple(_row(row) for row in rows),
        more=cast(int, fields["more"]),
    )
    change = records.ItemChange(session=session, item=item)
    return replace(folded, changes=(*folded.changes, change))


def _row(row: Mapping[str, JsonValue]) -> records.UseItemRow:
    return records.UseItemRow(
        label=marked(str(row["label"]), "outside" if row["outside"] else "harness"),
        amount=cast(int, row["amount"]),
        opens=cast(str | None, row["opens"]),
    )
