"""What the callers of an artifact's form rely on, the same for every type."""

import asyncio

import pytest

from lamplighter.core.artifact_edits import with_edits
from lamplighter.ports import (
    AddPart,
    ArtifactAt,
    ArtifactEdit,
    NewArtifact,
    Place,
    Unreadable,
    check_new_artifact,
)
from lamplighter.ports.artifact_check import check_artifact_change
from tests.artifact_forms import CASES, FormCase, bare, ids_from, made
from tests.artifact_kit import RUN, change

MOST_BYTES = 200_000


@pytest.fixture(params=CASES)
def case(request: pytest.FixtureRequest) -> FormCase:
    return CASES[request.param]()


def edits_of(case: FormCase, at: ArtifactAt, text: str) -> tuple[ArtifactEdit, ...]:
    scope = case.form.scope(at, None)
    edits = asyncio.run(case.form.rewrite(at, scope, text, ids_from(1000)))
    assert isinstance(edits, tuple), edits
    return edits


def test_the_same_text_and_ids_give_the_same_parts_and_the_store_takes_them(
    case: FormCase,
) -> None:
    parts = case.form.read(case.text, ids_from(0))
    assert parts == case.form.read(case.text, ids_from(0))
    assert isinstance(parts, tuple)
    new = NewArtifact(
        artifact_id="a-00000000000a",
        type=case.form.type,
        title="Lunch club",
        look=made(case.form, case.text).look,
        parts=parts,
        by=RUN,
        asker="run",
        outside=False,
    )
    assert check_new_artifact(new, MOST_BYTES, "test") is None


def test_what_is_written_reads_as_the_same_parts(case: FormCase) -> None:
    at = made(case.form, case.text)
    text = case.form.written(at, case.form.scope(at, None))
    assert bare(made(case.form, text)) == bare(at)


def test_the_same_text_again_gives_no_edit(case: FormCase) -> None:
    at = made(case.form, case.text)
    assert edits_of(case, at, case.form.written(at, case.form.scope(at, None))) == ()


def test_a_small_change_touches_one_part_and_keeps_every_id(case: FormCase) -> None:
    at = made(case.form, case.text, version=3)
    assert case.text.count(case.old) == 1
    edits = edits_of(case, at, case.text.replace(case.old, case.new))
    assert len(edits) == 1
    assert getattr(edits[0], "read_at", None) == 3
    after = with_edits(at, edits)
    assert [p.part_id for p in after.parts] == [p.part_id for p in at.parts]
    assert case.new in case.form.written(after, case.form.scope(after, None))
    assert check_artifact_change(change(*edits), MOST_BYTES, "test") is None


def test_a_part_put_in_leaves_every_other_as_it_is(case: FormCase) -> None:
    at = made(case.form, case.text)
    first = at.parts[0]
    place = Place(first.parent, first.part_id, first.part_id)
    if case.more is None:
        # A type that is always one part has no place for a second one.
        done = asyncio.run(case.form.insert(at, place, case.text, ids_from(1000)))
        assert isinstance(done, Unreadable) and all(done.problems)
        return
    edits = asyncio.run(case.form.insert(at, place, case.more, ids_from(1000)))
    assert isinstance(edits, tuple) and edits
    assert all(isinstance(edit, AddPart) for edit in edits)
    after = with_edits(at, edits)
    old = {part.part_id for part in at.parts}
    assert [p for p in after.parts if p.part_id in old] == list(at.parts)


def test_text_that_says_nothing_is_not_put_in(case: FormCase) -> None:
    at = made(case.form, case.text)
    place = Place(None, "last")
    done = asyncio.run(case.form.insert(at, place, " \n", ids_from(1000)))
    assert isinstance(done, Unreadable) and all(done.problems)


def test_every_part_is_in_its_own_scope_and_one_that_is_not_there_in_none(
    case: FormCase,
) -> None:
    at = made(case.form, case.text)
    everything = case.form.scope(at, None)
    assert everything == tuple(part.part_id for part in at.parts)
    for part in at.parts:
        scope = case.form.scope(at, part.part_id)
        assert part.part_id in scope
        # In reading order, with nothing between that is not in it.
        assert scope == tuple(each for each in everything if each in scope)
    assert case.form.scope(at, "p-ffffffffffff") == ()


def test_what_a_model_reads_has_ids_and_what_it_writes_has_none(
    case: FormCase,
) -> None:
    at = made(case.form, case.text)
    shown = asyncio.run(case.form.shown(at, None))
    assert isinstance(shown, str)
    assert at.parts[0].part_id in shown
    assert "p-0000" not in case.form.written(at, case.form.scope(at, None))


def test_every_part_has_a_word_and_a_short_label(case: FormCase) -> None:
    at = made(case.form, case.text)
    for part in at.parts:
        assert case.form.word(at, part)
        label = case.form.label(at, part.part_id)
        assert label and len(label) <= 256 and "\n" not in label


def test_what_goes_with_a_part_holds_it_or_nothing(case: FormCase) -> None:
    at = made(case.form, case.text)
    for part in at.parts:
        carried = case.form.carried(at, part.part_id)
        assert carried == () or part.part_id in carried
        under = {each.part_id for each in at.parts if each.parent == part.part_id}
        assert carried == () or under <= set(carried)
    assert case.form.carried(at, "p-ffffffffffff") == ()


def test_settings_that_mean_nothing_to_a_type_are_not_taken(case: FormCase) -> None:
    at = made(case.form, case.text)
    for part in at.parts:
        assert case.form.arranged(at, part, {"nonsense": 1}, ids_from(900)) is None


def test_a_whole_artifact_has_no_faults(case: FormCase) -> None:
    assert asyncio.run(case.form.faults(made(case.form, case.text))) == ()


def test_each_result_is_one_line(case: FormCase) -> None:
    results = asyncio.run(case.form.results(made(case.form, case.text)))
    assert isinstance(results, tuple)
    assert all(line and "\n" not in line for line in results)
