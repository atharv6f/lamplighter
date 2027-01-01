"""The act that saves what you typed into a document in the app."""

import dataclasses
from collections.abc import Iterator
from pathlib import Path

import pytest

from lamplighter.adapters import FakeWordReader, FakeWorkbookReader
from lamplighter.adapters.markdown_documents import DocumentTyping
from lamplighter.adapters.sqlite import SqliteEventLog
from lamplighter.app.link import OwnParts
from lamplighter.app.link.act_runner import Plan, Written
from lamplighter.app.link.artifact_change import ChangeParts
from lamplighter.app.link.artifacts import ArtifactParts
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.document_typing import (
    MOST_TYPED,
    TypingParts,
    document_type,
)
from lamplighter.app.readers import ArtifactReader
from lamplighter.core import artifact_parts
from lamplighter.core.artifact_changes import part_ids
from lamplighter.ports import ByYou, Failure
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    DocumentRun,
    DocumentTyped,
    DocumentTypeParams,
    DocumentTypeReturns,
)
from tests.artifact_kit import ARTIFACT, World, new, open_world, part_id
from tests.documents.kit import FORM, id_of, whole
from tests.link.test_notices import context_of
from tests.sheet_kit import NO_EXCEL
from tests.sqlite.helpers import run
from tests.things_kit import things_with


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    opened = open_world(tmp_path)
    parts = FORM.read("# Plan\n\nEat.\n\n- [ ] Soup", part_ids(part_id))
    assert isinstance(parts, tuple)
    made = dataclasses.replace(new(*parts), type="document")
    assert not isinstance(run(opened.store.make(made)), Failure)
    yield opened
    opened.connection.close()


def context(world: World) -> LinkContext:
    changes = artifact_parts.ArtifactParts(
        world.store,
        world.library,
        world.comments,
        {"document": FORM},
        FakeWorkbookReader(),
        FakeWordReader(),
        NO_EXCEL,
    )
    things = things_with({"artifact": ArtifactReader(world.library)})
    own = OwnParts(
        [
            things,
            ArtifactParts(world.library),
            ChangeParts(changes),
            TypingParts(DocumentTyping()),
        ]
    )
    log = SqliteEventLog(world.connection, {}, 200_000)
    return dataclasses.replace(context_of(log), own=own)


def typed(
    world: World,
    *pieces: DocumentTyped,
    version: int = 1,
    request: str = "request-1",
    artifact: str = ARTIFACT,
) -> object:
    """Give what the act answers, its save made as the act runner makes it."""
    params = DocumentTypeParams(
        artifact=artifact, version=version, typed=pieces, request_id=request
    )
    plan = run(document_type(context(world), params, "Lamplighter"))
    assert isinstance(plan, Plan) and isinstance(plan.way, Written)
    return run(plan.way.write())  # type: ignore[arg-type]


def wrote(world: World, was: str, now: str) -> DocumentTyped:
    return DocumentTyped(
        kind="write", part=id_of(world.now(), was), runs=(DocumentRun(text=now),)
    )


def test_all_that_was_typed_is_one_version_of_yours(world: World) -> None:
    soup = id_of(world.now(), "Soup")
    found = typed(
        world,
        wrote(world, "Eat", "Eat outside."),
        DocumentTyped(kind="tick", part=soup, done=True),
        DocumentTyped(
            kind="add",
            part=soup,
            like=soup,
            runs=(DocumentRun(text="Salt", bold=True),),
        ),
        DocumentTyped(kind="remove", part=id_of(world.now(), "Plan")),
    )
    assert isinstance(found, DocumentTypeReturns) and found.version == 2
    assert whole(world.now()) == "Eat outside.\n\n- [x] Soup\n- [ ] **Salt**"
    versions = run(world.library.versions(ARTIFACT))
    assert isinstance(versions, tuple)
    assert versions[-1].by == ByYou("Lamplighter") or versions[0].by == ByYou(
        "Lamplighter"
    )
    same = typed(world, wrote(world, "Eat", "Eat outside."), version=2, request="r-2")
    assert isinstance(same, DocumentTypeReturns) and same.version == 2


def test_the_same_request_again_saves_once(world: World) -> None:
    more = DocumentTyped(kind="add", runs=(DocumentRun(text="First."),))
    first = typed(world, more)
    assert isinstance(first, DocumentTypeReturns) and first.version == 2
    assert first.added == (world.now().parts[0].part_id,)
    assert typed(world, more) == first
    assert whole(world.now()).startswith("First.\n\n# Plan")


def test_only_typing_in_the_same_part_clashes(world: World) -> None:
    mine, other = wrote(world, "Eat", "Mine."), wrote(world, "Plan", "Other")
    typed(world, wrote(world, "Eat", "Theirs."), request="r-2")
    clash = typed(world, mine)
    assert isinstance(clash, Refusal) and clash.reason == "changed_since_shown"
    beside = typed(world, other, request="r-3")
    assert isinstance(beside, DocumentTypeReturns) and beside.version == 3
    assert whole(world.now()).startswith("# Other\n\nTheirs.")


def test_what_cannot_be_saved_is_refused(world: World) -> None:
    good = wrote(world, "Eat", "x")
    gone = DocumentTyped(kind="remove", part="p-ffffffffffff")
    for answer, reason in (
        (typed(world, good, gone), "bad_change"),
        (typed(world), "bad_request"),
        (typed(world, *[good] * (MOST_TYPED + 1)), "bad_request"),
        (typed(world, DocumentTyped(kind="write", part=good.part)), "bad_request"),
        (typed(world, DocumentTyped(kind="tick", part=good.part)), "bad_request"),
        (typed(world, DocumentTyped(kind="remove")), "bad_request"),
        (typed(world, good, version=9), "no_such"),
        (typed(world, good, artifact="a-ffffffffffff"), "no_such"),
    ):
        assert isinstance(answer, Refusal) and answer.reason == reason, answer
    assert world.now().version == 1


def test_typing_into_another_type_is_refused(world: World) -> None:
    made = dataclasses.replace(new(artifact_id="a-00000000000b"), type="page")
    assert not isinstance(run(world.store.make(made)), Failure)
    answer = typed(world, wrote(world, "Eat", "x"), artifact="a-00000000000b")
    assert isinstance(answer, Refusal) and answer.reason == "bad_request"
