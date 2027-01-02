"""The form of an artifact that may have tabs: each part goes to its own tab's form.

An artifact without tabs is what the form of its type says, unchanged.
"""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass

from lamplighter.core.artifact_tabs import (
    Tab,
    into_tab,
    tab_holding,
    tab_view,
    tabs_of,
    view_on,
)
from lamplighter.ports import (
    LAST,
    TAB,
    AddPart,
    ArtifactAt,
    ArtifactEdit,
    ArtifactForm,
    ArtifactPart,
    ArtifactType,
    Failure,
    JsonObject,
    NewPartId,
    Place,
    Unreadable,
)

# With more than this in all of them, a reading lists the tabs and shows none.
_MOST_SHOWN = 24_000
_NAME_A_TAB = "It has tabs. Name the part, or the tab, that you mean."
_LISTED = "It has {count} tabs. Read one by its id:"
_ALL_SHOWN = "It has {count} tabs, and all of them follow."


type _Ask = Callable[[ArtifactForm, ArtifactAt], Awaitable[tuple[str, ...] | Failure]]


@dataclass(frozen=True, slots=True)
class TabbedForm:
    """What an artifact of `own` type is written as, with or without tabs.

    Satisfies `ArtifactForm`. A tab's id stands for all that is in it.
    """

    forms: Mapping[ArtifactType, ArtifactForm]
    own: ArtifactType

    @property
    def type(self) -> ArtifactType:
        """The type the artifact was made as."""
        return self.own

    @property
    def how_to(self) -> str:
        """What a model is told of how to write one without tabs."""
        return self.forms[self.own].how_to

    def read(
        self, text: str, new_id: NewPartId, others: Sequence[ArtifactPart] = ()
    ) -> tuple[AddPart, ...] | Unreadable:
        """Give the first parts of one without tabs."""
        return self.forms[self.own].read(text, new_id, others)

    def blank(self, new_id: NewPartId) -> tuple[AddPart, ...]:
        """Give the first parts of one without tabs that has nothing in it yet."""
        return self.forms[self.own].blank(new_id)

    def scope(self, at: ArtifactAt, part_id: str | None) -> tuple[str, ...]:
        """Give a tab with all in it, or what the part's own form says."""
        return self._reach(at, part_id, lambda form, view: form.scope(view, part_id))

    def called(self, at: ArtifactAt, name: str) -> tuple[str, ...]:
        """Give each tab with this name or of this type, and each part in one."""
        if not tabs_of(at):
            return self.forms[self.own].called(at, name)
        said, found = name.casefold(), list[str]()
        for tab in tabs_of(at):
            if said in (tab.type, tab.name.casefold(), f"tab {tab.name}".casefold()):
                found.append(tab.part_id)
            found += self.forms[tab.type].called(tab_view(at, tab), name)
        return tuple(found)

    def carried(self, at: ArtifactAt, part_id: str) -> tuple[str, ...]:
        """Give a tab with all in it, or what the part's own form says."""
        return self._reach(at, part_id, lambda form, view: form.carried(view, part_id))

    def _reach(
        self,
        at: ArtifactAt,
        part_id: str | None,
        inside: Callable[[ArtifactForm, ArtifactAt], tuple[str, ...]],
    ) -> tuple[str, ...]:
        if not tabs_of(at):
            return inside(self.forms[self.own], at)
        if part_id is None:
            return tuple(part.part_id for part in at.parts)
        view, tab = view_on(at, part_id)
        if tab is None:
            return ()
        if tab.part_id == part_id:
            return (part_id, *(part.part_id for part in view.parts))
        return inside(self.forms[tab.type], view)

    def written(self, at: ArtifactAt, scope: Sequence[str]) -> str:
        """Give the parts of a scope, those of each tab under its name."""
        if not tabs_of(at):
            return self.forms[self.own].written(at, scope)
        texts = [
            (tab, self.forms[tab.type].written(tab_view(at, tab), inner))
            for tab, inner in _by_tab(at, scope)
        ]
        if len(texts) == 1:
            return texts[0][1]
        return "\n\n".join(f"[{tab.name}]\n{text}" for tab, text in texts)

    async def shown(self, at: ArtifactAt, part_id: str | None) -> str | Failure:
        """Give all tabs, a list of them when that is long, one tab or one part."""
        if not tabs_of(at):
            return await self.forms[self.own].shown(at, part_id)
        if part_id is None:
            return await self._all_shown(at)
        view, tab = view_on(at, part_id)
        if tab is None:
            return ""
        inner = None if part_id == tab.part_id else part_id
        return await self.forms[tab.type].shown(view, inner)

    async def _all_shown(self, at: ArtifactAt) -> str | Failure:
        tabs, pieces = tabs_of(at), list[str]()
        for tab in tabs:
            text = await self.forms[tab.type].shown(tab_view(at, tab), None)
            if isinstance(text, Failure):
                return text
            pieces.append(f"{_line(tab)}\n{text}")
        if sum(map(len, pieces)) <= _MOST_SHOWN:
            whole = _ALL_SHOWN.format(count=len(tabs))
            return "\n\n".join((whole, *pieces))
        return "\n".join((_LISTED.format(count=len(tabs)), *map(_line, tabs)))

    async def rewrite(
        self, at: ArtifactAt, scope: Sequence[str], text: str, new_id: NewPartId
    ) -> tuple[ArtifactEdit, ...] | Unreadable | Failure:
        """Give the edits that make the parts of a scope in one tab say `text`."""
        if not tabs_of(at):
            return await self.forms[self.own].rewrite(at, scope, text, new_id)
        touched = _by_tab(at, scope)
        if len(touched) != 1:
            return Unreadable((_NAME_A_TAB,))
        ((tab, inner),) = touched
        view = tab_view(at, tab)
        done = await self.forms[tab.type].rewrite(view, inner, text, new_id)
        if not isinstance(done, tuple):
            return done
        return into_tab(done, tab.part_id)

    async def insert(
        self, at: ArtifactAt, place: Place, text: str, new_id: NewPartId
    ) -> tuple[ArtifactEdit, ...] | Unreadable | Failure:
        """Give the edits that put what `text` says at a place in one tab."""
        if not tabs_of(at):
            return await self.forms[self.own].insert(at, place, text, new_id)
        tab = tab_holding(at, place.parent or place.beside)
        if tab is None:
            return Unreadable((_NAME_A_TAB,))
        if place.parent is None:
            # Beside a tab there are only tabs: text for one goes to its end.
            place = Place(None, LAST)
        elif place.parent == tab.part_id:
            place = Place(None, place.after, place.beside)
        view = tab_view(at, tab)
        done = await self.forms[tab.type].insert(view, place, text, new_id)
        return into_tab(done, tab.part_id) if isinstance(done, tuple) else done

    def arranged(
        self, at: ArtifactAt, part: ArtifactPart, asked: JsonObject, new_id: NewPartId
    ) -> tuple[ArtifactEdit, ...] | Unreadable | None:
        """Give the edits for a part in a tab. A tab itself isn't laid out."""
        view, tab = view_on(at, part.part_id)
        if tab is None:
            return self.forms[self.own].arranged(at, part, asked, new_id)
        if tab.part_id == part.part_id:
            return None
        own = next(each for each in view.parts if each.part_id == part.part_id)
        done = self.forms[tab.type].arranged(view, own, asked, new_id)
        return into_tab(done, tab.part_id) if isinstance(done, tuple) else done

    def word(self, at: ArtifactAt, part: ArtifactPart) -> str:
        """Give "tab" for a tab, or what the part's own form says."""
        view, tab = view_on(at, part.part_id)
        if tab is None:
            return self.forms[self.own].word(at, part)
        return (
            TAB
            if tab.part_id == part.part_id
            else self.forms[tab.type].word(view, part)
        )

    def words(self, part: ArtifactPart) -> str:
        """Give what the part of one without tabs says, for the search."""
        return self.forms[self.own].words(part)

    def label(self, at: ArtifactAt, part_id: str) -> str:
        """Give a tab's name, or what the part's own form says."""
        view, tab = view_on(at, part_id)
        if tab is None:
            return self.forms[self.own].label(at, part_id)
        if tab.part_id == part_id:
            return tab.name
        return self.forms[tab.type].label(view, part_id)

    async def faults(self, at: ArtifactAt) -> tuple[str, ...] | Failure:
        """Give what is wrong in every tab."""
        return await self._of_each(at, lambda form, view: form.faults(view))

    async def results(self, at: ArtifactAt) -> tuple[str, ...] | Failure:
        """Give what every tab works out."""
        return await self._of_each(at, lambda form, view: form.results(view))

    async def _of_each(self, at: ArtifactAt, ask: _Ask) -> tuple[str, ...] | Failure:
        if not tabs_of(at):
            return await ask(self.forms[self.own], at)
        found: list[str] = []
        for tab in tabs_of(at):
            said = await ask(self.forms[tab.type], tab_view(at, tab))
            if isinstance(said, Failure):
                return said
            found += [f"{tab.name}: {each}" for each in said]
        return tuple(found)


def _by_tab(at: ArtifactAt, scope: Sequence[str]) -> list[tuple[Tab, tuple[str, ...]]]:
    """Give each tab the scope touches, with the parts of the scope in it."""
    found: list[tuple[Tab, tuple[str, ...]]] = []
    wanted = set(scope)
    for tab in tabs_of(at):
        view = tab_view(at, tab)
        inner = tuple(p.part_id for p in view.parts if p.part_id in wanted)
        if inner or tab.part_id in wanted:
            found.append((tab, inner))
    return found


def _line(tab: Tab) -> str:
    return f'{tab.part_id} tab, {tab.type}: "{tab.name}"'
