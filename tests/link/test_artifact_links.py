"""What an artifact is linked with: its chat, a page's sheet, and what uses it."""

import dataclasses
from collections.abc import Iterator
from pathlib import Path

import pytest

from lamplighter.adapters.sqlite import (
    SqliteArtifactLibrary,
    SqliteArtifactStore,
    SqliteJobStore,
)
from lamplighter.app.link.artifact_links import artifact_links
from lamplighter.app.link.artifacts import ArtifactParts
from lamplighter.app.link.chat_links import ChatLinkParts
from lamplighter.app.link.handlers import READS
from lamplighter.app.link.own_parts import OwnParts
from lamplighter.app.link.session_shelf import SessionShelf
from lamplighter.core import Things
from lamplighter.core.user_message import user_message_payload
from lamplighter.ports import (
    ArtifactChange,
    Asker,
    ByRun,
    Failure,
    JobPut,
    SentLink,
    TakeOutPart,
    job_hash,
    job_json,
)
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    ArtifactLink,
    ArtifactLinksParams,
    ArtifactLinksReturns,
)
from tests.artifact_kit import ARTIFACT, YOU, new, text
from tests.job_life_kit import VENUE
from tests.link.chat_kit import ChatBench, chat_bench, run
from tests.link.linked_kit import answered, go_on, link_bench, set_up
from tests.page_kit import LOG, PAGE_PART, SHEET_ID, make_page, make_sheet
from tests.run_history import inbound

HERE, OTHER = "sess-here", "sess-other"


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[ChatBench]:
    """Two chats, and nothing made yet."""
    made = link_bench(chat_bench(tmp_path))
    own = made.context.own
    library = SqliteArtifactLibrary(made.connection)
    parts = [own.get(ChatLinkParts), own.get(Things), SessionShelf()]
    made.context = dataclasses.replace(
        made.context, own=OwnParts([*parts, ArtifactParts(library)])
    )
    answered(made, HERE, "Make me a training log", "Here it is.")
    answered(made, OTHER, "Hello", "Hello.")
    yield made
    made.connection.close()


def store(bench: ChatBench) -> SqliteArtifactStore:
    return SqliteArtifactStore(bench.connection, bench.clock, 1_000_000)


def made(
    bench: ChatBench, page_asker: Asker = "you", sheet_asker: Asker = "you"
) -> None:
    """A sheet, and a page that keeps its rows there."""
    make_sheet(store(bench), sheet_asker)
    run(bench.clock.sleep(60))
    library = bench.context.own.get(ChatLinkParts).artifacts
    make_page(store(bench), library, LOG, page_asker)


def links(bench: ChatBench, artifact: str = ARTIFACT) -> tuple[ArtifactLink, ...]:
    found = run(artifact_links(bench.context, ArtifactLinksParams(artifact=artifact)))
    assert isinstance(found, ArtifactLinksReturns), found
    return found.links


def told(found: tuple[ArtifactLink, ...]) -> list[tuple[object, ...]]:
    return [
        (each.how, each.id, each.title, each.artifact_type, each.rows) for each in found
    ]


def uses(bench: ChatBench, chat: str, artifact: str) -> None:
    """Send a message in the chat that links the artifact."""
    link = SentLink("artifact", artifact, "Training log", "Made up.", False)
    message = dataclasses.replace(inbound("m-1", "Look."), links=(link,))
    go_on(bench, chat, user_message_payload(message), "Seen.", native_id="m-1")


def test_a_page_names_its_sheet_and_the_sheet_names_the_page(bench: ChatBench) -> None:
    made(bench)
    assert told(links(bench)) == [("rows_in", SHEET_ID, "Training", "sheet", 2)]
    assert told(links(bench, SHEET_ID)) == [
        ("used_in", ARTIFACT, "Training log", "page", None)
    ]


def test_the_chat_it_was_made_in_comes_first(bench: ChatBench) -> None:
    by = ByRun(HERE, "run-1")
    asked = dataclasses.replace(new(text(1, "Hm.")), by=by)
    assert not isinstance(run(store(bench).make(asked)), Failure)
    uses(bench, OTHER, ARTIFACT)
    assert [(each.how, each.id) for each in links(bench)] == [
        ("made_in", HERE),
        ("used_in", OTHER),
    ]
    bench.deleted(HERE)
    assert [each.how for each in links(bench)] == ["used_in"]


def test_what_is_kept_here_is_named_too_since_you_alone_see_it(
    bench: ChatBench,
) -> None:
    made(bench, page_asker="private_run")
    # The page is kept here and the sheet is not.
    assert [each.id for each in links(bench, SHEET_ID)] == [ARTIFACT]
    assert [each.id for each in links(bench)] == [SHEET_ID]


def test_a_page_that_has_no_rows_of_a_sheet_kept_here_does_not_name_it(
    bench: ChatBench,
) -> None:
    made(bench, sheet_asker="private_run")
    assert links(bench) == ()


def test_a_page_that_let_go_of_its_sheet_is_not_named_there(bench: ChatBench) -> None:
    made(bench)
    change = ArtifactChange(
        ARTIFACT, "change-2", (TakeOutPart(PAGE_PART, 1),), YOU, "you", False
    )
    assert not isinstance(run(store(bench).save(change)), Failure)
    assert links(bench, SHEET_ID) == () == links(bench)


def test_an_id_that_was_never_made_is_refused(bench: ChatBench) -> None:
    asked = ArtifactLinksParams(artifact="a-0000000000ff")
    found = run(artifact_links(bench.context, asked))
    assert isinstance(found, Refusal) and found.reason == "no_such"


def test_the_app_can_ask_for_them() -> None:
    assert READS["artifact.links"] is artifact_links


def test_a_kept_page_names_the_job_until_the_job_lets_go(bench: ChatBench) -> None:
    made(bench)
    keeping = dataclasses.replace(VENUE, keeps=ARTIFACT)
    set_up(bench, keeping, "2026-12-01T09:00:00.000Z")
    assert told(links(bench)) == [
        ("rows_in", SHEET_ID, "Training", "sheet", 2),
        ("kept_by", "venue", "Venue", None, None),
    ]
    let_go = JobPut(VENUE, job_hash(job_json(keeping)), YOU)
    assert (
        run(SqliteJobStore(bench.connection).put(let_go, "2026-12-02T09:00:00.000Z"))
        is None
    )
    assert [each.how for each in links(bench)] == ["rows_in"]
