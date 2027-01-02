"""You delete a comment, bring it back and empty it, through the act runner.

The stores are the real SQLite ones. A comment's helper has a session of its
own, which goes and comes back with the comment.
"""

import dataclasses
import sqlite3
from pathlib import Path

import pytest

from lamplighter.adapters.sqlite import SqliteDeletedStore
from lamplighter.app.kept_things import KeptThings
from lamplighter.app.link import MARKS
from lamplighter.app.link.comments import CommentsLink
from lamplighter.app.readers import CommentReader
from lamplighter.core import Deleted, Thing
from lamplighter.core.deleted_use import spent_before_delete
from lamplighter.core.event_types import (
    SESSION_BROUGHT_BACK,
    SESSION_DELETED,
    SESSION_EMPTIED,
)
from lamplighter.ports import (
    AUDIT_FOLDER,
    COMMENT_CHANNEL,
    Accepted,
    ActChange,
    ArtifactComment,
    ArtifactStore,
    ByYou,
    CommentedText,
    Event,
    Failure,
    Inbound,
    NewComment,
    Sender,
    ThingName,
    comment_session_id,
)
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_records import (
    ArtifactCommentDeleteParams,
    ArtifactCommentParams,
    ArtifactCommentReplyParams,
)
from tests.artifact_kit import ARTIFACT, YOU, part_id
from tests.link.act_kit import refused
from tests.link.test_deleted import (
    artifact,
    bring_back,
    changes_of,
    delete_artifact,
    done,
    empty,
    gone,
    later,
    listed,
    titles,
)
from tests.link.test_manage_sessions import CLIENT, Bench, chats_bench, run

SHORTER = "c-000000000001"
WARMER = "c-000000000002"


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    bench = chats_bench(tmp_path)
    artifact(bench)
    say(bench, SHORTER, "Shorter")
    return bench


def say(bench: Bench, comment_id: str, words: str) -> None:
    """Write a comment on the artifact's part, and let its helper begin.

    Its first message was routed, and the one of a second try waits.
    """
    params = ArtifactCommentParams(
        comment=comment_id,
        artifact=ARTIFACT,
        part=part_id(1),
        version=1,
        marked=None,
        text=words,
        session=None,
        written_in_chat=True,
        request_id=bench.request(),
    )
    assert isinstance(bench.act("artifact.comment", params), dict)
    session = comment_session_id(comment_id)
    sent = Inbound(
        channel=COMMENT_CHANNEL,
        native_id=f"{comment_id}-1",
        conversation=session,
        sender=Sender(id="owner", verified=True),
        kind="message",
        text=words,
        sent_at="2026-01-01T00:00:00.000Z",
        received_at="2026-01-01T00:00:00.000Z",
        commented=CommentedText(1, "The part says Bread.", False),
    )
    for native_id in (sent.native_id, f"{comment_id}-2"):
        row = run(bench.inbox.accept(dataclasses.replace(sent, native_id=native_id)))
        assert isinstance(row, Accepted), row
        if native_id == sent.native_id:
            routed = run(bench.inbox.mark_routed(row.inbox_id, session, 1))
            assert not isinstance(routed, Failure), routed
    bench.started(session)
    bench.save(session, "note", {"text": f"The part says Bread. {words}"})


async def add(bench: Bench, comment_id: str, words: str) -> None | Failure:
    comments = bench.context.own.get(CommentsLink).artifacts.comments
    return await comments.add(
        NewComment(
            comment_id=comment_id,
            artifact_id=ARTIFACT,
            part_id=part_id(1),
            at_version=1,
            marked=None,
            session_id=None,
            written_in_chat=True,
            text=words,
            by=YOU,
            asker="you",
            outside=False,
        )
    )


def on_it(bench: Bench) -> tuple[ArtifactComment, ...]:
    """Give every comment the artifact shows."""
    comments = bench.context.own.get(CommentsLink).artifacts.comments
    found = run(comments.on(ARTIFACT))
    assert not isinstance(found, Failure), found
    return found


def helper(bench: Bench, comment_id: str = SHORTER) -> tuple[Event, ...]:
    """Give what is saved of a comment's helper."""
    found = run(bench.log.read(comment_session_id(comment_id), 0))
    assert not isinstance(found, Failure), found
    return found


def delete(bench: Bench, comment_id: str = SHORTER) -> object:
    params = ArtifactCommentDeleteParams(comment=comment_id, request_id=bench.request())
    return bench.act("artifact.comment_delete", params)


def said_of_sessions(bench: Bench, kind: str) -> list[JsonValue]:
    """Give the session each notice of this kind names."""
    events = run(bench.log.tail(0, 100))
    assert not isinstance(events, Failure)
    return [each.payload["session"] for each in events if each.type == kind]


def words_left(connection: sqlite3.Connection) -> str:
    return "".join(connection.iterdump())


def rows_with(bench: Bench, words: str) -> dict[str, int]:
    """Count the rows of each table that hold these words."""
    found: dict[str, int] = {}
    for line in bench.connection.iterdump():
        if line.startswith("INSERT INTO") and words in line:
            table = line.split('"')[1]
            found[table] = found.get(table, 0) + 1
    return found


def test_a_deleted_comment_goes_with_its_helper_and_leaves_the_artifact(
    bench: Bench,
) -> None:
    say(bench, WARMER, "Warmer")
    library = bench.context.own.get(CommentsLink).artifacts.library
    before = run(library.get(ARTIFACT))
    done(delete(bench), bench)
    # Its helper was stopped first.
    assert bench.helpers == [("let go", SHORTER)]
    assert [each.comment_id for each in on_it(bench)] == [WARMER]
    assert helper(bench) == ()
    assert len(helper(bench, WARMER)) == 2
    assert run(library.get(ARTIFACT)) == before
    assert titles(bench) == [("comment", "Shorter")]
    session = comment_session_id(SHORTER)
    assert said_of_sessions(bench, SESSION_DELETED) == [session]
    change = changes_of(bench, ThingName("comment", SHORTER))[-1]
    assert (change.what, change.by) == ("deleted", ByYou(CLIENT))
    assert change.before == {"artifact": ARTIFACT}


def test_what_a_deleted_comment_spent_is_kept_without_its_words(bench: Bench) -> None:
    session = comment_session_id(SHORTER)
    bench.save(session, "run_started", {"trigger": "comment"}, run_id="run-1")
    bench.save(session, "model_response", {"cost_micro_dollars": 700}, run_id="run-1")
    done(delete(bench), bench)
    events = run(bench.log.tail(0, 100))
    assert not isinstance(events, Failure)
    (gone_,) = (each for each in events if each.type == SESSION_DELETED)
    assert [(s.micro_dollars, s.runs) for s in spent_before_delete(gone_)] == [(700, 0)]
    assert "Shorter" not in str(gone_.payload)


def test_a_comment_comes_back_with_its_helper_and_is_worked_on_again(
    bench: Bench,
) -> None:
    before, session = on_it(bench), helper(bench)
    rows = rows_with(bench, "Shorter")
    assert rows == {
        "act_requests": 1,
        "artifact_comment_lines": 1,
        "events": 1,
        "inbox": 2,
    }
    delete(bench)
    # What was deleted, and each row it had, and none of them where it was.
    assert rows_with(bench, "Shorter") == {"deleted_things": 1, "deleted_rows": 5}
    done(bring_back(bench, "comment", SHORTER), bench)
    assert on_it(bench) == before
    assert helper(bench) == session
    assert rows_with(bench, "Shorter") == rows
    assert bench.helpers[-1] == ("take up", SHORTER)
    assert titles(bench) == []
    assert said_of_sessions(bench, SESSION_BROUGHT_BACK) == [
        comment_session_id(SHORTER)
    ]
    gone(bring_back(bench, "comment", SHORTER))


def test_only_a_comment_that_is_there_is_deleted(bench: Bench) -> None:
    refused(delete(bench, WARMER), "no_such")
    refused(delete(bench, "c-1"), "no_such")
    delete(bench)
    refused(delete(bench), "no_such")
    reply = ArtifactCommentReplyParams(
        comment=SHORTER, after=1, text="More", request_id=bench.request()
    )
    refused(bench.act("artifact.comment_reply", reply), "no_such")


def test_one_on_a_deleted_artifact_is_not_deleted_by_itself(bench: Bench) -> None:
    delete_artifact(bench, bench.context.own.get(KeptThings).artifacts)
    refused(delete(bench), "no_such")
    assert bench.helpers == []


def test_the_id_of_a_deleted_comment_is_not_taken_again(bench: Bench) -> None:
    delete(bench)
    again = run(add(bench, SHORTER, "Shorter"))
    assert isinstance(again, Failure)
    assert (again.kind, again.detail) == ("conflict", {"check": "same_comment"})


def test_the_mark_moves_with_a_delete_and_with_what_comes_back(bench: Bench) -> None:
    async def mark() -> object:
        return await MARKS["comments"](bench.context)

    say(bench, WARMER, "Warmer")
    marks = [run(mark())]
    delete(bench)
    marks.append(run(mark()))
    later(bench, minutes=1)
    # One goes and the other is back, so there are as many lines as before.
    delete(bench, WARMER)
    bring_back(bench, "comment", SHORTER)
    marks.append(run(mark()))
    assert len(set(marks)) == 3


def test_a_link_to_a_deleted_comment_says_so(bench: Bench) -> None:
    parts = bench.context.own.get(CommentsLink).artifacts
    reader = CommentReader(
        parts.comments, parts.library, SqliteDeletedStore(bench.connection)
    )
    name = ThingName("comment", SHORTER)
    assert isinstance(run(reader(name)), Thing)
    delete(bench)
    assert run(reader(name)) == Deleted(name, kept_here=False)


def test_a_long_comment_is_listed_by_its_first_words(bench: Bench) -> None:
    say(bench, WARMER, "Warm " * 40)
    delete(bench, WARMER)
    assert titles(bench) == [("comment", ("Warm " * 40)[:80])]


def test_an_emptied_comment_leaves_none_of_its_words(
    bench: Bench, tmp_path: Path
) -> None:
    session = comment_session_id(SHORTER)
    packets = tmp_path / AUDIT_FOLDER / session
    packets.mkdir(parents=True)
    delete(bench)
    assert "Shorter" in words_left(bench.connection)
    done(empty(bench), bench)
    assert "Shorter" not in words_left(bench.connection)
    assert not packets.exists()
    assert said_of_sessions(bench, SESSION_EMPTIED) == [session]
    gone(bring_back(bench, "comment", SHORTER))
    changes = changes_of(bench, ThingName("comment", SHORTER))
    assert [each.what for each in changes] == ["deleted", "emptied"]


def test_an_emptied_artifact_takes_its_comments_and_their_helpers(
    bench: Bench,
) -> None:
    say(bench, WARMER, "Warmer")
    delete(bench)
    delete_artifact(bench, bench.context.own.get(KeptThings).artifacts)
    answer = empty(bench)
    done(answer, bench)
    assert isinstance(answer, dict) and answer["emptied"] == 2
    left = words_left(bench.connection)
    assert "Shorter" not in left and "Warmer" not in left and "Bread" not in left
    assert listed(bench).things == ()
    assert ("let go", WARMER) in bench.helpers
    for kind in (SESSION_DELETED, SESSION_EMPTIED):
        assert set(map(str, said_of_sessions(bench, kind))) == {
            comment_session_id(SHORTER),
            comment_session_id(WARMER),
        }
    gone(bring_back(bench, "comment", SHORTER))


def test_an_emptying_cut_short_before_the_artifact_goes_is_done_again(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    kept = bench.context.own.get(KeptThings)
    delete_artifact(bench, kept.artifacts)
    things = run(kept.listed())
    assert not isinstance(things, Failure)

    async def killed(self: ArtifactStore, artifact_id: str, by: ByYou) -> None:
        raise KeyboardInterrupt

    with monkeypatch.context() as patched:
        patched.setattr(type(kept.artifacts.store), "empty", killed)
        with pytest.raises(KeyboardInterrupt):
            run(kept.emptying(things, YOU, "2026-01-01T00:00:00.000Z"))
    assert titles(bench) == [("artifact", "Picnic plan")]
    assert "Shorter" not in words_left(bench.connection)
    emptying = run(kept.emptying(things, YOU, "2026-01-01T00:00:00.000Z"))
    assert emptying == ActChange()
    assert titles(bench) == []
