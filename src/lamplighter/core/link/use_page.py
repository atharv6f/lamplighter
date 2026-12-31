"""What the Usage page shows of some days: the sum, each day, and what took it."""

from collections import defaultdict
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from lamplighter.core.link.marked_text import marked
from lamplighter.core.link.use_facts import moment
from lamplighter.core.link.use_names import UseNames
from lamplighter.core.link.use_tally import Place, UseTally
from lamplighter.core.use_record import ModelName, work_of
from lamplighter.ports import owner_records as records

# The most rows of one list. A list this long is searched, not read.
MOST_ROWS = 500


@dataclass(frozen=True, slots=True)
class _Took:
    """One thing that cost money or time, its moment, and where it belongs."""

    place: Place
    model: ModelName
    at: int
    cost: int = 0
    unpriced: int = 0
    ms: int = 0


@dataclass(frozen=True, slots=True)
class _Group:
    """What a row is of, with its name when it has one of its own."""

    kind: records.UseKind
    id: str | None = None
    name: str | None = None
    outside: bool = False


@dataclass(frozen=True, slots=True)
class _Cell:
    """What was took on a day, with the chat or job, folder and model it is of."""

    day: date
    took: _Took
    thing: _Group
    folder: _Group
    model: _Group


@dataclass(frozen=True, slots=True)
class UseShown:
    """The page's numbers for the days asked for."""

    total: records.UseAmount
    days: tuple[records.UseDay, ...]
    things: tuple[records.UseRow, ...]
    folders: tuple[records.UseRow, ...]
    models: tuple[records.UseRow, ...]


@dataclass(frozen=True, slots=True)
class UsePick:
    """Which days are counted, both ends among them, and what is kept of them.

    With nothing in `keep` everything is. What it names of chats, jobs and
    folders widens the count, and so do its models, but a thing must fit both.
    """

    first: date
    last: date
    keep: tuple[records.UseKey, ...] = ()


def use_shown(
    tally: UseTally,
    names: UseNames,
    pick: UsePick,
    zone: ZoneInfo,
    on_this_mac: Collection[str],
) -> UseShown:
    """Count what the pick keeps. `on_this_mac` are the models that cost nothing."""
    cells = [
        cell
        for cell in _cells(tally, names, zone, pick.first)
        if pick.first <= cell.day <= pick.last and _kept(cell, pick.keep)
    ]

    def amount(some: Iterable[_Cell]) -> records.UseAmount:
        took = [cell.took for cell in some]
        return records.UseAmount(
            cost=sum(each.cost for each in took),
            unpriced_calls=sum(
                each.unpriced for each in took if each.model.name not in on_this_mac
            ),
            work_ms=sum(each.ms for each in took),
        )

    def rows(by: Mapping[_Group, Sequence[_Cell]]) -> tuple[records.UseRow, ...]:
        found = [_row(group, amount(some)) for group, some in by.items()]
        return tuple(sorted(found, key=_most_first))[:MOST_ROWS]

    days, things, folders, models = (
        defaultdict[date, list[_Cell]](list),
        defaultdict[_Group, list[_Cell]](list),
        defaultdict[_Group, list[_Cell]](list),
        defaultdict[_Group, list[_Cell]](list),
    )
    for cell in cells:
        days[cell.day].append(cell)
        things[cell.thing].append(cell)
        folders[cell.folder].append(cell)
        models[cell.model].append(cell)
    return UseShown(
        total=amount(cells),
        days=tuple(
            records.UseDay(day=day.isoformat(), took=amount(days[day]))
            for day in sorted(days)
        ),
        things=rows(things),
        folders=rows(folders),
        models=rows(models),
    )


def _cells(
    tally: UseTally, names: UseNames, zone: ZoneInfo, first: date
) -> Iterator[_Cell]:
    # Most of a long log is older than the days shown. Its days are not worked
    # out, which takes longer than all the rest.
    since = datetime.combine(first, time(), zone).timestamp() * 1_000
    # A chat has many calls, so its two groups are worked out once.
    groups: dict[Place, tuple[_Group, _Group]] = {}
    labels = tally.model_labels()
    for took in _took(tally):
        if took.at < since:
            continue
        if took.place not in groups:
            groups[took.place] = _groups_of(took.place, tally, names)
        thing, folder = groups[took.place]
        day = moment(took.at, zone).date()
        yield _Cell(day, took, thing, folder, _model_group(took.model, labels))


def _took(tally: UseTally) -> Iterator[_Took]:
    for placed in tally.runs():
        for call in placed.run.models:
            unpriced = int(call.cost is None)
            yield _Took(placed.place, call.model, call.at, call.cost or 0, unpriced)
        # A helper works while the call that started it does, so its time is
        # counted there already.
        if not placed.helper:
            for work in work_of(placed.run):
                yield _Took(placed.place, work.model, work.at, ms=work.ms)
    for each in tally.spends():
        spent = each.spent
        yield _Took(
            each.place,
            spent.model,
            spent.at,
            spent.micro_dollars,
            spent.unpriced,
            spent.ms,
        )


def _groups_of(place: Place, tally: UseTally, names: UseNames) -> tuple[_Group, _Group]:
    """Give the row a place has in the list of chats and jobs, and of folders."""
    if place.kind == "deleted":
        return _Group("deleted_chats"), _Group("deleted_chats")
    if place.kind == "comment":
        return _Group("comments"), _Group("comments")
    told = names.told(place, tally)
    if place.kind == "job":
        if told.name is None:
            return _Group("deleted_jobs"), _Group("jobs")
        return _Group("job", place.id, told.label, told.outside), _Group("jobs")
    chat = tally.chat(place.id) if place.kind == "chat" else None
    if chat is None or told.name is None:
        return _Group("other"), _Group("other")
    thing = _Group("chat", place.id, chat.title or None, told.outside)
    if chat.folder is None or told.folder is None:
        return thing, _Group("no_folder")
    return thing, _Group("folder", chat.folder, told.folder)


def _model_group(model: ModelName, labels: Mapping[str, str]) -> _Group:
    # What the service noted outside a run names no model.
    if not model.name:
        return _Group("other")
    return _Group("model", model.name, labels.get(model.name, model.label))


def _kept(cell: _Cell, keep: Sequence[records.UseKey]) -> bool:
    def fits(kept: Sequence[records.UseKey], groups: Sequence[_Group]) -> bool:
        return not kept or any(
            (key.kind, key.id) == (group.kind, group.id)
            for key in kept
            for group in groups
        )

    models = [key for key in keep if key.kind == "model"]
    others = [key for key in keep if key.kind != "model"]
    return fits(models, [cell.model]) and fits(others, [cell.thing, cell.folder])


def _row(group: _Group, took: records.UseAmount) -> records.UseRow:
    source = "outside" if group.outside else "you"
    return records.UseRow(
        key=records.UseKey(kind=group.kind, id=group.id),
        name=None if group.name is None else marked(group.name, source),
        took=took,
    )


def _most_first(row: records.UseRow) -> tuple[int, int, str]:
    name = "" if row.name is None else row.name.text
    return -row.took.cost, -row.took.work_ms, name
