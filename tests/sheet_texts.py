"""A made-up sheet as a model writes it, and short ways to change it in a test."""

import json
from collections.abc import Sequence

from lamplighter.adapters.ironcalc_calculator import IronCalcCalculator
from lamplighter.adapters.sheet_form import SheetForm
from lamplighter.core.artifact_edits import with_edits
from lamplighter.core.sheet import SheetTable, read_sheet
from lamplighter.ports import (
    ArtifactAt,
    ArtifactEdit,
    ArtifactForm,
    ArtifactHead,
    Failure,
    NewPartId,
    Place,
    Unreadable,
)
from tests.artifact_kit import ARTIFACT, PLAIN, part_id
from tests.sheet_kit import TODAY
from tests.sqlite.helpers import run

FORM: ArtifactForm = SheetForm(IronCalcCalculator(()), lambda: TODAY)

RECEIPTS = """
{"name": "Receipts", "note": "January",
 "columns": [
  {"name": "Date", "type": "date"},
  {"name": "Where", "type": "text", "key": true},
  {"name": "Amount", "type": "money", "currency": "$", "total": "=SUM([Amount])"},
  {"name": "Share", "type": "percent", "decimals": 0,
   "formula": "=[Amount]/SUM([Amount])"}],
 "numbers": [{"name": "Most", "type": "money", "currency": "$",
              "formula": "=MAX([Amount])"}],
 "rows": [
  {"Date": "2026-01-11", "Where": "Alma", "Amount": 30, "_from": {"email": "Bill"}},
  {"Date": "2026-01-09", "Where": "City Taxi", "Amount": "$1,022.50"},
  {"Date": "2025-12-30", "Where": "Rail", "Amount": 64}]}
"""


def ids_from(first: int) -> NewPartId:
    """Give new ids in order, from this number on."""
    numbers = iter(range(first, first + 10_000))
    return lambda: part_id(next(numbers))


def made(text: str) -> ArtifactAt:
    """Give the sheet that a text makes, as it is once saved."""
    parts = FORM.read(text, ids_from(1))
    assert not isinstance(parts, Unreadable), parts
    head = ArtifactHead(ARTIFACT, "sheet", "Receipts", False, False, 3, "", "", None)
    return with_edits(ArtifactAt(head, 3, PLAIN, ()), parts)


def tables(at: ArtifactAt) -> tuple[SheetTable, ...]:
    """Give the tables of a sheet."""
    return read_sheet(at.parts)


def the(at: ArtifactAt, name: str) -> str:
    """Give the id of a column, a number or a table by its name."""
    return next(part.part_id for part in at.parts if part.name == name)


def row(at: ArtifactAt, number: int) -> str:
    """Give the id of a row of the first table, from 0."""
    return tables(at)[0].rows[number].part_id


def _unused(at: ArtifactAt) -> NewPartId:
    """Give ids from 500 on that no part has, for one change after another."""
    taken = {part.part_id for part in at.parts}
    return ids_from(next(n for n in range(500, 10_000) if part_id(n) not in taken))


def rewritten(
    at: ArtifactAt, part: str | None, text: object
) -> tuple[ArtifactEdit, ...] | Unreadable | Failure:
    """Have the form write a part, or the whole sheet, anew."""
    said = text if isinstance(text, str) else json.dumps(text)
    return run(FORM.rewrite(at, FORM.scope(at, part), said, _unused(at)))


def inserted(
    at: ArtifactAt, place: Place, text: object
) -> tuple[ArtifactEdit, ...] | Unreadable | Failure:
    """Have the form add something at a place."""
    return run(FORM.insert(at, place, json.dumps(text), _unused(at)))


def after(
    at: ArtifactAt, edits: Sequence[ArtifactEdit] | Unreadable | Failure
) -> ArtifactAt:
    """Give the sheet with edits saved, which must be edits."""
    assert isinstance(edits, tuple), edits
    return with_edits(at, edits)


def problems(result: object) -> str:
    """Give what was wrong in a text that must be refused."""
    assert isinstance(result, Unreadable), result
    return "\n".join(result.problems)
