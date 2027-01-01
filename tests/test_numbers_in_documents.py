"""A number in a document follows the sheet in another tab that works it out."""

import asyncio
import json
from dataclasses import replace

import pytest

from lamplighter.adapters.ironcalc_calculator import IronCalcCalculator
from lamplighter.adapters.markdown_documents import DocumentTyping, MarkdownDocuments
from lamplighter.adapters.sheet_form import SheetForm
from lamplighter.core.artifact_changes import Edited, Refused, edits_for, since
from lamplighter.core.artifact_edits import with_edits
from lamplighter.core.artifact_tabs import tab_view, tabs_of
from lamplighter.core.following_numbers import FollowingNumbers
from lamplighter.core.sheet_numbers import numbers_in
from lamplighter.ports import (
    ArtifactAt,
    ArtifactForm,
    ArtifactLibrary,
    ArtifactPart,
    ArtifactType,
    JsonObject,
    SheetCalculator,
    TypedWords,
    Unreadable,
)
from tests.artifact_forms import ids_from, made
from tests.sheet_kit import TODAY, FailingCalculator

CALCULATOR = IronCalcCalculator(())
DOCUMENTS = MarkdownDocuments()
FORMS: dict[ArtifactType, ArtifactForm] = {
    "document": DOCUMENTS,
    "sheet": SheetForm(CALCULATOR, lambda: TODAY),
}
BUDGET: JsonObject = {
    "name": "For two",
    "columns": [
        {"name": "What", "key": True},
        {"name": "Both", "type": "money", "currency": "$", "total": "=SUM([Both])"},
        {"name": "Note"},
    ],
    "numbers": [
        {
            "name": "Each pays",
            "type": "money",
            "currency": "$",
            "formula": "=SUM([Both])/2",
        }
    ],
    "rows": [{"What": "Flights", "Both": 284}, {"What": "Hotel", "Both": 900}],
}
PLAN = (
    "The trip comes to [$1](<sheet:Budget!Both>) for two, "
    "**[$2](<sheet:budget!each pays>)** each."
)
TABLE = "| What | Cost |\n| --- | --- |\n| All | [$1](<sheet:For two!Both>) |"


class OneArtifact:
    """A library that has one artifact, as it is now and was at each version."""

    def __init__(self, at: ArtifactAt) -> None:
        """Hold it."""
        self.at = at

    async def get(self, artifact_id: str) -> ArtifactAt:
        """Give it."""
        return self.at

    async def get_at(self, artifact_id: str, version: int) -> ArtifactAt:
        """Give it, whatever the version."""
        return self.at

    async def part_at(
        self, artifact_id: str, version: int, part_id: str
    ) -> ArtifactPart | None:
        """Give one part of it."""
        return next((p for p in self.at.parts if p.part_id == part_id), None)


def asked(at: ArtifactAt, *changes: JsonObject) -> object:
    ids = ids_from(500 + 100 * len(at.parts))
    return asyncio.run(edits_for(FORMS, at, since(at, at), changes, ids))


def changed(at: ArtifactAt, *changes: JsonObject) -> ArtifactAt:
    done = asked(at, *changes)
    assert isinstance(done, Edited), done
    return with_edits(at, done.edits)


def trip(plan: str = PLAN) -> ArtifactAt:
    """Give a plan in the first tab, and what it costs in the second."""
    at = changed(
        made(DOCUMENTS, "Our trip."),
        {
            "do": "add_tab",
            "type": "sheet",
            "name": "Budget",
            "text": json.dumps(BUDGET),
        },
    )
    first = at.parts[1].part_id
    return changed(at, {"do": "write", "part": first, "text": plan})


def library(at: ArtifactAt, by: SheetCalculator = CALCULATOR) -> FollowingNumbers:
    held: ArtifactLibrary = OneArtifact(at)  # type: ignore[assignment]
    return FollowingNumbers(held, by, lambda: TODAY)


def read(at: ArtifactAt, by: SheetCalculator = CALCULATOR) -> ArtifactAt:
    found = asyncio.run(library(at, by).get("a"))
    assert isinstance(found, ArtifactAt)
    return found


def plan(at: ArtifactAt) -> ArtifactAt:
    return tab_view(at, tabs_of(at)[0])


def written(at: ArtifactAt) -> str:
    view = plan(at)
    return DOCUMENTS.written(view, DOCUMENTS.scope(view, None))


def said(at: ArtifactAt) -> list[object]:
    return [run["text"] for part in at.parts for run in numbers_in(part.body)]


def row(at: ArtifactAt, words: str) -> str:
    return next(p.part_id for p in at.parts if words in str(p.body.values()))


def test_a_number_says_what_its_sheet_works_out() -> None:
    at = trip()
    assert said(read(at)) == ["$1,184.00", "$592.00"]
    hotel: JsonObject = {
        "do": "write",
        "part": row(at, "Hotel"),
        "text": '{"Both": 1000}',
    }
    assert said(read(changed(at, hotel))) == ["$1,284.00", "$642.00"]


def test_one_in_a_table_follows_too() -> None:
    assert said(read(trip(TABLE))) == ["$1,184.00"]


def test_it_is_written_with_the_names_as_they_are_now() -> None:
    at = trip()
    tab = tabs_of(at)[1].part_id
    at = changed(at, {"do": "name_tab", "part": tab, "name": "All costs"})
    assert written(read(at)) == (
        "The trip comes to [$1,184.00](<sheet:All costs!Both>) for two, "
        "**[$592.00](<sheet:All costs!Each pays>)** each."
    )


@pytest.mark.parametrize(
    "name",
    ["Budget", "Under <$2k>", "50%25 back", "50% off", "R\\>D", "Q&amp;A", "[x]"],
)
def test_writing_it_as_it_was_changes_nothing(name: str) -> None:
    at = trip()
    tab = tabs_of(at)[1].part_id
    if name != "Budget":
        at = changed(at, {"do": "name_tab", "part": tab, "name": name})
    at = read(at)
    before = written(at).replace("$1,184.00", "$999.00")
    part = plan(at).parts[0].part_id
    done = asked(at, {"do": "write", "part": part, "text": before})
    assert isinstance(done, Refused | Edited)
    assert not isinstance(done, Edited) or done.edits == ()


@pytest.mark.parametrize("name", ["Budget!Hotel", "Costs!Both", "Budget!Note"])
def test_a_number_there_is_not_is_refused_with_those_there_are(name: str) -> None:
    at = trip()
    part = plan(at).parts[0].part_id
    text = f"It is [$5](<sheet:{name}>)."
    done = asked(at, {"do": "write", "part": part, "text": text})
    assert isinstance(done, Refused)
    assert f"no number {name} in a sheet" in done.why
    assert "Budget!Both, Budget!Each pays." in done.why


def test_with_no_other_tab_there_is_none_to_follow() -> None:
    parts = DOCUMENTS.read(PLAN, ids_from(1))
    assert isinstance(parts, Unreadable)
    assert "none in another tab" in parts.problems[0]


def test_one_whose_number_is_gone_keeps_its_words_and_is_told_of() -> None:
    at = read(trip())
    at = with_words(at)
    at = changed(at, {"do": "remove", "part": tabs_of(at)[1].part_id})
    assert said(read(at)) == ["$1,184.00", "$592.00"]
    faults = asyncio.run(DOCUMENTS.faults(plan(at)))
    assert isinstance(faults, tuple)
    assert len(faults) == 2 and "$1,184.00 followed a number" in faults[0]
    # A model that writes the text again doesn't have to know what is gone.
    text = written(at).replace("for two", "for both")
    part = plan(at).parts[0].part_id
    again = changed(at, {"do": "write", "part": part, "text": text})
    assert said(again) == ["$1,184.00", "$592.00"]


def with_words(at: ArtifactAt) -> ArtifactAt:
    """Give it as the store has it after its text was written with these words."""
    return replace(at, parts=read(at).parts)


def test_a_sheet_that_cannot_be_worked_out_leaves_the_words() -> None:
    assert said(read(trip(), FailingCalculator())) == ["$1", "$2"]


def test_one_part_that_is_read_alone_follows() -> None:
    at = trip()
    part = plan(at).parts[0].part_id
    found = asyncio.run(library(at).part_at("a", 1, part))
    assert isinstance(found, ArtifactPart)
    assert [run["text"] for run in numbers_in(found.body)] == ["$1,184.00", "$592.00"]


def test_what_you_type_round_a_number_keeps_it() -> None:
    view = plan(read(trip()))
    part = view.parts[0]
    runs = part.body["runs"]
    assert isinstance(runs, list | tuple)
    typed: list[JsonObject] = [{"text": "Now: "}]
    typed += [run for run in runs if isinstance(run, dict)]
    typed.append({"text": " odd", "number": "not an id"})
    edits = DocumentTyping().edits(
        view, (TypedWords(part.part_id, tuple(typed)),), ids_from(900)
    )
    assert isinstance(edits, tuple)
    after = with_edits(view, edits)
    assert said(after) == ["$1,184.00", "$592.00"]
    assert str(after.parts[0].body["runs"]).count("number") == 2
