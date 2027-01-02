"""What a step, a question and an undo show of Lamplighter's own pages, as records."""

from typing import cast

from lamplighter.core.link.marked_text import marked
from lamplighter.ports import PageChange, PageLink, from_stored
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonValue

# The key of what a question on such a change shows whole.
OWN_CHANGE = "own_change"


def page_links(saved: JsonValue) -> tuple[records.PageLink, ...] | None:
    """Give the rows and buttons a step's result holds, or None for a result of none."""
    if not isinstance(saved, list):
        return None
    return tuple(_page_link(from_stored(PageLink, each)) for each in saved)


def _page_link(link: PageLink) -> records.PageLink:
    # A row about one thing holds its name, which may have come from outside. A
    # page's own button has the harness's words.
    source = "harness" if link.id is None else "outside"
    note_source = "outside" if link.note_outside else "harness"
    return records.PageLink(
        page=cast(records.OwnPage, link.page),
        id=link.id,
        title=marked(link.title, source),
        note=None if link.note is None else marked(link.note, note_source),
        act=link.act,
    )


def own_change_record(change: PageChange) -> records.OwnChange:
    """Give the change as the link gives it. Its line may hold a name of yours."""
    return records.OwnChange(
        line=marked(change.line, "harness"),
        was=change.was,
        page=cast(records.OwnPage, change.page),
        id=change.id,
    )


def own_change_asked(whole: JsonValue) -> records.OwnChange | None:
    """Give the change a question would make, or None for any other question."""
    change = whole.get(OWN_CHANGE) if isinstance(whole, dict) else None
    return (
        None if change is None else own_change_record(from_stored(PageChange, change))
    )
