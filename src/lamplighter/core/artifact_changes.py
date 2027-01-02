"""Turns the changes a model asks for into the edits the store saves.

A change names a part by its id, and says in plain text what it should be.
What a part's text means is its form's to know. This decides where a change
goes, and whether the part is still as the model read it.
"""

import json
import re
from collections.abc import Callable, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field, replace

from lamplighter.core.artifact_edits import object_in, with_edits
from lamplighter.core.artifact_tabs import (
    tab_holding,
    tab_view,
    tabs_of,
    types_in,
    view_on,
)
from lamplighter.core.change_meant import meant, says_only_of_the_table, with_ids
from lamplighter.core.tab_changes import tab_edits
from lamplighter.core.tabbed_form import TabbedForm
from lamplighter.ports import (
    COLUMN,
    FIRST,
    LAST,
    ROW,
    ArtifactAt,
    ArtifactEdit,
    ArtifactForm,
    ArtifactPart,
    ArtifactType,
    Failure,
    JsonObject,
    MovePart,
    NewPartId,
    Place,
    ShapePart,
    TakeOutPart,
    Unreadable,
    WriteCells,
    is_part_id,
)


@dataclass(frozen=True, slots=True)
class Edited:
    """The edits of a call, and the artifact as it is with them saved.

    `not_made` says of each change that looked for words not found why it
    wasn't made, in sentences for the model that asked.
    """

    at: ArtifactAt
    edits: tuple[ArtifactEdit, ...]
    not_made: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Refused:
    """Why a change can't be made, in sentences for the model that asked."""

    why: str


@dataclass(frozen=True, slots=True)
class _LeftOut:
    """Why one change can't be made, which says nothing of the changes beside it."""

    why: str


@dataclass(frozen=True, slots=True)
class Since:
    """What others did to the artifact since the version the model read.

    `before` is the artifact as the model read it. `changed` are the parts
    that are other than they were then, the new ones included, and `gone`
    those no longer there.
    """

    before: ArtifactAt
    changed: frozenset[str] = field(default_factory=frozenset[str])
    gone: frozenset[str] = field(default_factory=frozenset[str])


def since(before: ArtifactAt, now: ArtifactAt) -> Since:
    """Give what changed between the version the model read and now."""
    here = {part.part_id for part in now.parts}
    return Since(
        before,
        frozenset(
            part.part_id
            for part in now.parts
            if max(part.contents_since, part.layout_since) > before.version
        ),
        frozenset(part.part_id for part in before.parts) - here,
    )


async def edits_that_fit(
    forms: Mapping[ArtifactType, ArtifactForm],
    now: ArtifactAt,
    apart: Since,
    changes: Sequence[JsonObject],
    new_id: NewPartId,
) -> Edited | Refused | Failure:
    """Give the edits for the changes, less those that miss what they are for.

    A model that asks for fifteen changes often has the words of one a little
    wrong, or a change that says nothing but where. Sent back whole, it writes all
    fifteen again, which on this Mac takes a minute. Every other reason refuses them
    all, above all a part that somebody else changed: a save gives the model a newer
    version, and with that it could write over their words without having read
    them. So do words that an earlier change of the call took away: saved, it would
    leave the owner without what the later one was to keep.
    """
    form = TabbedForm(forms, now.head.type)
    at, edits, not_made = now, list[ArtifactEdit](), list[str]()
    settled = frozenset[str]()
    for number, given in enumerate(changes, start=1):
        where = "" if len(changes) == 1 else f"Change {number}: "
        change = with_ids(form, (apart.before, at), given)
        asked = _Asked(form, at, apart, change, new_id, settled)
        done = await _one(asked)
        if isinstance(done, Failure):
            return done
        if isinstance(done, (_LeftOut, Refused)):
            alone = await _one(replace(asked, at=now, settled=frozenset()))
            if isinstance(alone, tuple):
                return Refused(f"{where}{done.why} {_AN_EARLIER_ONE}")
            if isinstance(done, Refused):
                return Refused(where + done.why)
            not_made.append(where + done.why)
            continue
        if isinstance(done, Unreadable):
            return Refused("\n".join(done.problems))
        settled |= asked.settled_by_it()
        at = with_edits(at, done)
        edits += done
    if now.parts and not at.parts:
        return Refused(_LEAVES_NOTHING)
    # One that you emptied yourself is no reason to refuse what is done elsewhere.
    empty = {t.part_id for t in tabs_of(now) if not tab_view(now, t).parts}
    for tab in tabs_of(at):
        if tab.part_id not in empty and not tab_view(at, tab).parts:
            return Refused(_LEAVES_A_TAB_EMPTY.format(name=_quoted(tab.name)))
    return Edited(at, tuple(edits), tuple(not_made))


async def edits_for(
    forms: Mapping[ArtifactType, ArtifactForm],
    now: ArtifactAt,
    apart: Since,
    changes: Sequence[JsonObject],
    new_id: NewPartId,
) -> Edited | Refused | Failure:
    """Give the edits for all the changes, or why one of them can't be made.

    The changes are made one after another, each on what the ones before it
    leave. One that can't be made refuses them all, so what is saved is all
    that was asked or nothing. `changes` have passed the tool's schema.
    """
    done = await edits_that_fit(forms, now, apart, changes, new_id)
    if isinstance(done, Edited) and done.not_made:
        return Refused(done.not_made[0])
    return done


# Told only that the words aren't there, a model that could see them in what it had
# read sent the same again until its run was ended.
_AN_EARLIER_ONE = (
    "It could be made alone: an earlier change of this call is in its way. Leave one"
    " of the two out. A heading is taken out or written with its whole section, and"
    " write without a part writes everything."
)

# Only the end is looked at, so a call may take all out and add something else.
_LEAVES_NOTHING = (
    "That takes out everything there is. To put something else in its place, use write."
)
_LEAVES_A_TAB_EMPTY = (
    "That takes out everything in the tab {name}. To take the tab itself out, use"
    " remove with its id."
)


@dataclass(frozen=True, slots=True)
class _Asked:
    """One change, and all that is needed to make it.

    `settled` are the parts that earlier changes of the call took out or wrote anew.
    """

    form: TabbedForm
    at: ArtifactAt
    apart: Since
    change: JsonObject
    new_id: NewPartId
    settled: frozenset[str] = frozenset()

    def settled_by_it(self) -> frozenset[str]:
        """Give the parts whose end this change says, when it takes out or writes."""
        part, form = self.said("part"), self.form
        if self.said("do") == "remove" and part is not None:
            return frozenset(form.carried(self.at, part))
        if self.said("do") == "write":
            # The type's name stands for all of it, as no part does.
            return frozenset(form.scope(self.at, None if part == form.type else part))
        return frozenset()

    def said(self, name: str) -> str | None:
        """Give one of the change's texts, or None when it was left out."""
        value = self.change.get(name)
        return value if isinstance(value, str) else None

    def has(self, part_id: str) -> bool:
        """Say whether the part is there now."""
        return any(part.part_id == part_id for part in self.at.parts)

    def is_row(self, part_id: str) -> bool:
        """Say whether the part is a row of cells."""
        return any(p.part_id == part_id and p.kind == ROW for p in self.at.parts)

    def parent_of(self, part_id: str) -> str | None:
        """Give what the part is under."""
        return next(p.parent for p in self.at.parts if p.part_id == part_id)

    def roots(self, parts: Sequence[str]) -> tuple[str, ...]:
        """Give those of the parts that are under no other of them."""
        return tuple(each for each in parts if self.parent_of(each) not in parts)


type _Done = tuple[ArtifactEdit, ...] | Refused | _LeftOut | Unreadable | Failure


async def _one(asked: _Asked) -> _Done:
    change = meant(asked.form, asked.at, asked.change)
    if isinstance(change, str):
        return Refused(change)
    asked = replace(asked, change=change)
    if _is_out_already(asked):
        return ()
    for name in ("part", "after", "before"):
        named = asked.said(name)
        if named is not None and not _is_there(asked, name, named):
            return Refused(_not_there(asked, named))
    return await _made(asked)


async def _made(asked: _Asked) -> _Done:
    match asked.said("do"):
        case "replace":
            return await _replace(asked)
        case "write":
            return await _write(asked)
        case "add":
            return await _add(asked)
        case "remove":
            return _remove(asked)
        case "arrange":
            return _arrange(asked)
        case "add_tab" | "name_tab" | "copy_tab":
            return tab_edits(asked.form.forms, asked.at, asked.change, asked.new_id)
        case _:
            return _move(asked)


def _is_out_already(asked: _Asked) -> bool:
    """Say whether a part to remove went with an earlier change of this call.

    A model that takes out a heading often takes out each part under it as well. A
    part that a replace ran together with another is not out: its words still stand.
    """
    part = asked.said("part")
    return (
        asked.said("do") == "remove"
        and part is not None
        and part in asked.settled
        and _went(asked, part)
    )


def _went(asked: _Asked, part: str) -> bool:
    read = asked.apart
    return _held(read.before, part) and part not in read.gone and not asked.has(part)


def _is_there(asked: _Asked, name: str, named: str) -> bool:
    return (name == "after" and named in (FIRST, LAST)) or asked.has(named)


def _not_there(asked: _Asked, named: str) -> str:
    if named in asked.apart.gone:
        return f"The part {named} was taken out since you read it. {_READ_AGAIN}"
    if _went(asked, named):
        return f"An earlier change of this call takes {named} out."
    if is_part_id(named):
        return f"No part has the id {named}. {_READ_AGAIN}"
    if types_in(asked.at, None) == ("page",):
        return f'"{named}" is no part\'s id. {_A_PLACE_IN_A_PAGE}'
    return (
        f'"{named}" is no part\'s id. An id is p- and 12 letters or digits, and'
        " read_artifact gives each part's."
    )


# A page is one part, so nothing inside it has an id that a change could name.
_A_PLACE_IN_A_PAGE = (
    "To put something at a place in a page, use replace: give a line that is there"
    " as old, and that line with yours beside it as new."
)
_READ_AGAIN = "Read the artifact again."


_NEEDS_OLD = (
    "replace needs old, the words in it now, and new, the words in their place. To"
    " give a part a whole new text, use write with part and text."
)


async def _replace(asked: _Asked) -> _Done:
    # Words that are there exactly once can't land in the wrong place, so it
    # doesn't matter that the part has changed since it was read.
    old, new = asked.said("old"), asked.said("new")
    if old is None and _is_a_whole_text(asked):
        # A new text for one part, and no words to look for, can only mean write.
        # A model that was refused here sent the same again until its run ended.
        return await _write(asked)
    if new is None:
        # A model often gives the new words as `text`, as the other changes take them.
        new = asked.said("text")
    if old is None or new is None:
        # Never guessed to be the whole part anew: "$750" for a sentence with a
        # price in it would take the sentence out.
        says_nothing = old is None and new is None
        return _LeftOut(_NEEDS_OLD) if says_nothing else Refused(_NEEDS_OLD)
    scope = asked.form.scope(asked.at, asked.said("part"))
    text = asked.form.written(asked.at, scope)
    count = text.count(old)
    if count == 0 and _in_braces(old) and _in_braces(new):
        old, new = _without_braces(old), _without_braces(new)
        count = text.count(old)
    if count == 0:
        return _LeftOut(_not_in_it(asked, asked.said("old") or ""))
    if count > 1 and _is_its_name(asked, text, old):
        # Its formulas follow a new name by themselves.
        renamed = json.dumps({"name": new}, ensure_ascii=False)
        return await asked.form.rewrite(asked.at, scope, renamed, asked.new_id)
    if count > 1:
        return _LeftOut(
            f"The words {_quoted(old)} are there {count} times. Give more of the words"
            " around them, or the part they are in."
        )
    if asked.said("new") is None and _says_around(text, old, new):
        return Refused("replace needs new: only the words in place of old.")
    return await asked.form.rewrite(
        asked.at, scope, text.replace(old, new), asked.new_id
    )


def _in_braces(text: str) -> bool:
    bare = text.strip()
    return bare.startswith("{") and bare.endswith("}") and bool(bare[1:-1].strip())


def _without_braces(text: str) -> str:
    """Give the fields of an object as they stand among others.

    A table's filter is read in braces of its own, and in the table's text it stands
    among the other fields without them.
    """
    return text.strip()[1:-1] if _in_braces(text) else text


def _not_in_it(asked: _Asked, old: str) -> str:
    # The words are often right and the part's id is another's. Told where they
    # are, a model needs no second reading of the whole.
    holds = [
        part.part_id
        for part in asked.at.parts
        for text in (asked.form.written(asked.at, (part.part_id,)),)
        if old in text or _without_braces(old) in text
    ]
    if not holds:
        return (
            f"The words {_quoted(old)} aren't there. Copy them exactly, with their"
            " marks."
        )
    return (
        f"The words {_quoted(old)} aren't in {asked.said('part')}. They are in"
        f" {', '.join(holds[:_MOST_HOLDING])}."
    )


# Words in more parts than this are too common for a list to help.
_MOST_HOLDING = 5


def _is_its_name(asked: _Asked, text: str, old: str) -> bool:
    """Say whether `old` is the name of a sheet's column, and else only in formulas.

    A column that is added up says its own name twice: once as its name, and once in
    its total, such as =SUM([Amount]).
    """
    part = asked.said("part")
    if all(p.part_id != part or p.kind != COLUMN for p in asked.at.parts):
        return False
    elsewhere = text.replace(f"[{old}]", "").replace(f"[@{old}]", "")
    named = f'"name": {json.dumps(old, ensure_ascii=False)}'
    return named in elsewhere and elsewhere.count(old) == 1


def _says_around(text: str, old: str, new: str) -> bool:
    """Say whether `new` repeats what stands around `old` in its line.

    It is then the whole line anew, and in the place of `old` it would say the
    rest of the line twice.
    """
    before, _, after = text.partition(old)
    start, end = before.rpartition("\n")[2].strip(), after.partition("\n")[0].strip()
    # A mark alone, such as a full stop or a list's sign, says nothing.
    return (len(start) > 2 and new.strip().startswith(start)) or (
        len(end) > 2 and new.strip().endswith(end)
    )


def _is_a_whole_text(asked: _Asked) -> bool:
    """Say whether a change gives a new text that leaves all other parts alone.

    A heading stands for its whole section. A model that gives only the new
    heading would lose the rest, so it is told of write instead. A table is the
    same, but for a text that says only how it is looked at or what it is called:
    there, what is left out stays. Only a sheet's parts are written this way:
    "$750" for a sentence with a price in it would take the sentence out.
    """
    part, text, new = asked.said("part"), asked.said("text"), asked.said("new")
    if part is None or (text is None) == (new is None):
        return False
    said = text or new or ""
    if text is None and not object_in(said):
        # `new` is meant for a few words, unless it is an object, as write takes it.
        return False
    if view_on(asked.at, part)[0].head.type != "sheet":
        return False
    scope = asked.form.scope(asked.at, part)
    return says_only_of_the_table(said) or len(scope) == 1


async def _write(asked: _Asked) -> _Done:
    text, part = asked.said("text"), asked.said("part")
    if text is None:
        # A replace that gives a whole new text may have it as `new`.
        text = asked.said("new")
    if text is None:
        return Refused("write needs text: all that it is to say from now on.")
    if part is not None and asked.is_row(part):
        return await _write_row(asked, part, text)
    clash = _clash(asked, part, asked.form.scope)
    if clash is not None:
        return clash
    named = _on_a_board(asked, part)
    if named is not None and _is_one_line_of_words(text):
        typed = asked.form.arranged(asked.at, named, {"text": text}, asked.new_id)
        if typed is not None:
            return typed
    scope = asked.form.scope(asked.at, part)
    done = await asked.form.rewrite(asked.at, scope, text, asked.new_id)
    if isinstance(done, tuple) and _takes_all_out(done, asked.roots(scope)):
        return Refused("The text says nothing. To take a part out, use remove.")
    if isinstance(done, tuple) and (left := _rows_left_out(asked, text, done)):
        return Refused(_LEAVES_ROWS_OUT.format(rows=left))
    if isinstance(done, tuple) and _leaves_columns_out(asked, text, done):
        return Refused(_LEAVES_COLUMNS_OUT)
    return done


def _on_a_board(asked: _Asked, part: str | None) -> ArtifactPart | None:
    """Give the part when it is on a whiteboard, where each has one line of words."""
    found = next((each for each in asked.at.parts if each.part_id == part), None)
    if found is None or view_on(asked.at, part)[0].head.type != "whiteboard":
        return None
    return found


# What a box or an arrow is written with, as in `b6: Pay` and `b5 -> b6`.
_A_PIECE_OF_A_BOARD = re.compile(r"[{}\n]|->|→|^\s*[a-z]\d{1,3}:")


def _is_one_line_of_words(text: str) -> bool:
    return bool(text.strip()) and _A_PIECE_OF_A_BOARD.search(text.strip()) is None


_LEAVES_ROWS_OUT = (
    "This text leaves out {rows} of the rows that are there. To change a row, write to"
    " its own id. To take one out, use remove. To have these rows alone, write the"
    " table with its `columns` too."
)


def _rows_left_out(asked: _Asked, text: str, edits: Sequence[ArtifactEdit]) -> int:
    """Count the rows a text without columns would take out.

    It is no whole table, so its rows are most likely the ones to change, and the
    others would be lost.
    """
    gone = {edit.part_id for edit in edits if isinstance(edit, TakeOutPart)}
    rows = sum(part.part_id in gone and part.kind == ROW for part in asked.at.parts)
    return 0 if '"columns"' in text else rows


_LEAVES_COLUMNS_OUT = (
    "This text leaves out columns that are there, and their cells would go. To add a"
    ' column, use add with {"columns": [{ ... }]} and the table as part. To take one'
    " out, use remove. To have these columns alone, write the table with its `rows`"
    " too."
)


def _leaves_columns_out(
    asked: _Asked, text: str, edits: Sequence[ArtifactEdit]
) -> bool:
    """Say whether a text without rows would take a column with its cells out.

    A model gives only the new column this way, and all the others would be lost.
    """
    gone = {edit.part_id for edit in edits if isinstance(edit, TakeOutPart)}
    tables = {
        part.parent
        for part in asked.at.parts
        if part.kind == COLUMN and part.part_id in gone
    }
    have_rows = any(p.kind == ROW and p.parent in tables for p in asked.at.parts)
    return have_rows and '"rows"' not in text


def _takes_all_out(edits: Sequence[ArtifactEdit], roots: Sequence[str]) -> bool:
    gone = {edit.part_id for edit in edits if isinstance(edit, TakeOutPart)}
    return len(gone) == len(edits) > 0 and gone >= set(roots)


async def _write_row(asked: _Asked, row: str, text: str) -> _Done:
    # The store compares a row cell by cell, so two people can write in two
    # cells of one row. It needs the version the writer read, not the newest.
    scope = asked.form.scope(asked.at, row)
    done = await asked.form.rewrite(asked.at, scope, text, asked.new_id)
    if not isinstance(done, tuple):
        return done
    read_at = asked.apart.before.version
    return tuple(
        replace(edit, read_at=read_at) if isinstance(edit, WriteCells) else edit
        for edit in done
    )


async def _add(asked: _Asked) -> _Done:
    text = asked.said("text")
    if text is None:
        return Refused("add needs text: what to put there.")
    place = _place(asked, moved=())
    if isinstance(place, Refused):
        return place
    done = await asked.form.insert(asked.at, place, text, asked.new_id)
    if isinstance(done, tuple):
        # What is added to a sheet may also set its filter or the color of a row, and
        # somebody may have set another since the read.
        set_anew = {edit.part_id for edit in done if isinstance(edit, ShapePart)}
        if set_anew & asked.apart.changed:
            return _changed_since(asked.apart, set_anew & asked.apart.changed)
    return done


def _remove(asked: _Asked) -> _Done:
    part = asked.said("part")
    if part is None:
        return _LeftOut("remove needs part.")
    if part in asked.settled and asked.form.type != "sheet":
        # The new text stands, and this would take a piece of it out again. A sheet
        # keeps the rows that a table's text leaves out, so there it is a new change.
        return Refused(
            f"An earlier write of this call wrote {part} anew. What its text leaves"
            " out is gone by itself, so leave this remove out."
        )
    clash = _clash(asked, part, asked.form.carried)
    if clash is not None:
        return clash
    roots = asked.roots(asked.form.carried(asked.at, part))
    if not roots:
        return Refused(_STAYS)
    return tuple(TakeOutPart(each, asked.at.version) for each in roots)


_STAYS = "That part always stays where it is."


def _arrange(asked: _Asked) -> _Done:
    # Only the app asks for this one, when you drag something or type on it. No
    # model is told of it: where things stand is worked out by code, and words
    # it writes go through the other kinds.
    named, text = asked.said("part"), asked.said("settings")
    part = next((each for each in asked.at.parts if each.part_id == named), None)
    if part is None or text is None:
        return Refused("arrange needs part and settings.")
    edits = asked.form.arranged(asked.at, part, object_in(text), asked.new_id)
    return Refused("That part can't be laid out so.") if edits is None else edits


def _move(asked: _Asked) -> _Done:
    part = asked.said("part")
    if part is None:
        return Refused("move needs part.")
    clash = _clash(asked, part, asked.form.carried)
    if clash is not None:
        return clash
    beside = asked.said("after") or asked.said("before")
    if beside in asked.form.carried(asked.at, part):
        return Refused("A part can't be moved to a place inside itself.")
    moved = asked.roots(asked.form.carried(asked.at, part))
    if not moved:
        return Refused(_STAYS)
    place = _place(asked, moved)
    if isinstance(place, Refused):
        return place
    edits: list[ArtifactEdit] = []
    after = place.after
    for each in moved:
        edits.append(MovePart(each, asked.at.version, place.parent, after))
        after = each
    return tuple(edits)


def _place(asked: _Asked, moved: Sequence[str]) -> Place | Refused:
    """Give the place a change names, as if the parts to move were not there."""
    if moved and not _stays_in_its_tab(asked, moved[0]):
        return Refused(_OTHER_TAB)
    after, before = asked.said("after"), asked.said("before")
    if after is None and before is None and not moved:
        # A model that names only a part to add to means to put it after that.
        after = asked.said("part")
    if after is None and before is None:
        return Refused(
            "Give after or before with a part's id. after can also be first or last."
        )
    if after in (FIRST, LAST):
        return Place(_tab_meant(asked), after)
    if after is not None:
        # What is moved may stand in what it is moved after. The part named is
        # itself never moved, so one is always left. A part that always stays
        # carries none.
        roots = asked.roots(asked.form.carried(asked.at, after)) or (after,)
        left = [each for each in roots if each not in moved]
        return Place(asked.parent_of(after), left[-1], after)
    if before is None:
        raise ValueError("one of the two is given")
    parent = asked.parent_of(before)
    beside = [
        part.part_id
        for part in asked.at.parts
        if part.parent == parent and part.part_id not in moved
    ]
    at = beside.index(before)
    return Place(parent, FIRST if at == 0 else beside[at - 1], before)


_OTHER_TAB = (
    "A part stays in its tab. To have it in another one, add it there and remove it"
    " here."
)


def _stays_in_its_tab(asked: _Asked, moved: str) -> bool:
    beside = asked.said("after") or asked.said("before")
    if beside is None or beside in (FIRST, LAST):
        return True
    one, other = tab_holding(asked.at, moved), tab_holding(asked.at, beside)
    if one is None or other is None:
        return one is other
    # A tab goes beside a tab, and what is in one stays there.
    is_tab = one.part_id == moved, other.part_id == beside
    return all(is_tab) or (not any(is_tab) and one == other)


def _tab_meant(asked: _Asked) -> str | None:
    """Give the tab whose start or end a change means, by the part it names."""
    part = asked.said("part")
    tab = tab_holding(asked.at, part)
    if tab is None or (tab.part_id == part and asked.said("do") == "move"):
        return None
    return tab.part_id


def _clash[Part: (str, str | None)](
    asked: _Asked, part: Part, touches: Callable[[ArtifactAt, Part], Sequence[str]]
) -> Refused | None:
    """Refuse a change that would undo what somebody else did since the read.

    `touches` gives the parts that a change of this kind on a part touches.
    """
    apart = asked.apart
    touched = frozenset(touches(asked.at, part))
    if part is None or _held(apart.before, part):
        touched |= frozenset(touches(apart.before, part))
    clashing = touched & (apart.changed | apart.gone)
    return _changed_since(apart, clashing) if clashing else None


def _changed_since(apart: Since, clashing: AbstractSet[str]) -> Refused:
    named = ", ".join(sorted(clashing)[:10])
    return Refused(
        f"Somebody changed this since version {apart.before.version}: {named}."
        f" {_READ_AGAIN}"
    )


def _held(at: ArtifactAt, part_id: str) -> bool:
    return any(part.part_id == part_id for part in at.parts)


def _quoted(words: str, most: int = 80) -> str:
    line = " ".join(words.split())
    return f'"{line}"' if len(line) <= most else f'"{line[:most]}…"'


def part_ids(id_for: Callable[[int], str]) -> NewPartId:
    """Give the ids of a call's new parts one after another, always the same ones."""
    given = 0

    def new_id() -> str:
        nonlocal given
        given += 1
        return id_for(given)

    return new_id
