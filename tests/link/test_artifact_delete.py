"""You delete an artifact in the app, through the act runner."""

from pathlib import Path

import pytest

from lamplighter.ports.owner_records import ArtifactDeleteParams
from tests.artifact_kit import ARTIFACT
from tests.link.test_deleted import artifact, bring_back, done, gone, titles
from tests.link.test_manage_sessions import Bench, chats_bench, run


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return chats_bench(tmp_path)


def delete(bench: Bench, which: str = ARTIFACT, request: str = "") -> object:
    params = ArtifactDeleteParams(artifact=which, request_id=request or bench.request())
    return bench.act("artifact.delete", params)


def test_a_deleted_artifact_is_listed_and_comes_back_as_it_was(bench: Bench) -> None:
    library = artifact(bench).library
    before = run(library.get(ARTIFACT))
    done(delete(bench), bench)
    assert run(library.get(ARTIFACT)) != before
    assert titles(bench) == [("artifact", "Picnic plan")]
    done(bring_back(bench, "artifact", ARTIFACT), bench)
    assert run(library.get(ARTIFACT)) == before
    assert titles(bench) == []


def test_a_second_press_leaves_it_deleted_since_the_first(bench: Bench) -> None:
    library = artifact(bench).library
    request = bench.request()
    first = delete(bench, request=request)
    done(first, bench)
    deleted = run(library.deleted())
    assert delete(bench, request=request) == first
    done(delete(bench), bench)
    assert run(library.deleted()) == deleted


def test_one_that_never_was_is_not_deleted(bench: Bench) -> None:
    gone(delete(bench))
