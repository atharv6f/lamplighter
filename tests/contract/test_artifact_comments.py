"""The promises of ArtifactComments, and of a line saved with a change."""

from collections.abc import Iterator
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import cast

import pytest

from lamplighter.ports import (
    ArtifactComment,
    CommentLine,
    CommentState,
    MarkedWords,
    NewComment,
    NewCommentLine,
    TakeOutPart,
    WritePart,
)
from tests.artifact_kit import (
    ARTIFACT,
    CONFLICT,
    RUN,
    YOU,
    World,
    change,
    done,
    ids,
    new,
    open_world,
    refusal,
    scrubbing,
    text,
)
from tests.redaction_kit import NO_SECRETS
from tests.sqlite.helpers import failure_of, run

ONE, TWO = ids(1, 2)
FIRST_COMMENT, SECOND_COMMENT = "c-000000000001", "c-000000000002"
MARKED = MarkedWords("the ", "bread", " and jam")
ASKED = NewComment(
    comment_id=FIRST_COMMENT,
    artifact_id=ARTIFACT,
    part_id=ONE,
    at_version=1,
    marked=MARKED,
    session_id="s-lunch",
    written_in_chat=True,
    text="Which bread?",
    by=YOU,
    asker="you",
    outside=False,
)
ANSWER = NewCommentLine(FIRST_COMMENT, 1, "done", "Rye.")


@pytest.fixture(params=["sqlite", "scrubbing"])
def world(tmp_path: Path, request: pytest.FixtureRequest) -> Iterator[World]:
    opened = open_world(tmp_path)
    opened.make(text(1, "Bread"), text(2, "Cheese"))
    yield opened if request.param == "sqlite" else scrubbing(opened, NO_SECRETS)
    opened.connection.close()


def on(world: World) -> tuple[ArtifactComment, ...]:
    comments = run(world.comments.on(ARTIFACT))
    assert isinstance(comments, tuple), comments
    return comments


def answer(world: World, line: NewCommentLine = ANSWER) -> object:
    return run(world.comments.add_line(line, RUN, "run", False))


def test_a_comment_is_saved_with_its_first_line(world: World) -> None:
    assert run(world.comments.add(ASKED)) is None
    at = "2026-11-26T07:35:12.345Z"
    first = CommentLine(1, at, YOU, "waiting", "Which bread?", None)
    assert on(world) == (
        ArtifactComment(
            FIRST_COMMENT, ARTIFACT, ONE, 1, MARKED, "s-lunch", True, lines=(first,)
        ),
    )
    whole = replace(
        ASKED,
        comment_id=SECOND_COMMENT,
        part_id=None,
        marked=None,
        session_id=None,
        written_in_chat=False,
    )
    world.clock.wall += timedelta(seconds=1)
    assert run(world.comments.add(whole)) is None
    assert [c.comment_id for c in on(world)] == [FIRST_COMMENT, SECOND_COMMENT]
    assert (on(world)[1].part_id, on(world)[1].marked) == (None, None)
    assert on(world)[1].written_in_chat is False


def test_a_comment_on_a_thing_in_a_page_keeps_where_it_stood(world: World) -> None:
    thing = MarkedWords("", "Rent", "", at="main > p:nth-of-type(2)")
    assert run(world.comments.add(replace(ASKED, marked=thing))) is None
    assert on(world)[0].marked == thing


def test_the_same_comment_again_writes_nothing(world: World) -> None:
    run(world.comments.add(ASKED))
    before = on(world)
    assert run(world.comments.add(ASKED)) is None
    assert on(world) == before
    for other in (
        replace(ASKED, text="Which jam?"),
        replace(ASKED, part_id=TWO),
        replace(ASKED, by=RUN),
        replace(ASKED, written_in_chat=False),
    ):
        refused = refusal(run(world.comments.add(other)))
        assert refused == ("conflict", "same_comment", ())


def test_a_comment_that_does_not_fit_is_invalid(world: World) -> None:
    for wrong in (
        replace(ASKED, comment_id="c-1"),
        replace(ASKED, artifact_id="a-0000000000ff"),
        replace(ASKED, part_id=ids(9)[0]),
        replace(ASKED, part_id="1"),
        replace(ASKED, session_id="not an id"),
        replace(ASKED, at_version=0),
        replace(ASKED, at_version=2),
        replace(ASKED, text=""),
    ):
        assert refusal(run(world.comments.add(wrong)))[0] == "invalid_input"
    huge = replace(ASKED, text="x" * 30_000)
    assert refusal(run(world.comments.add(huge)))[0] == "too_large"
    assert on(world) == ()


def test_a_comment_stays_when_its_part_is_gone(world: World) -> None:
    run(world.comments.add(ASKED))
    world.saved(TakeOutPart(ONE, 1))
    assert on(world)[0].marked == MARKED
    late = replace(ASKED, comment_id=SECOND_COMMENT)
    assert run(world.comments.add(late)) is None
    gone = replace(ASKED, comment_id="c-000000000003", at_version=2)
    assert refusal(run(world.comments.add(gone)))[0] == "invalid_input"


def test_a_line_goes_after_the_last_one_its_writer_saw(world: World) -> None:
    run(world.comments.add(ASKED))
    assert answer(world) is None
    assert answer(world) is None
    last = on(world)[0].lines[-1]
    assert (last.number, last.by, last.state, last.text) == (2, RUN, "done", "Rye.")
    late = replace(ANSWER, text="White.")
    assert refusal(answer(world, late)) == ("conflict", "comment_moved", ())
    early = replace(ANSWER, after=3)
    assert refusal(answer(world, early)) == ("conflict", "comment_moved", ())
    never = replace(ANSWER, comment_id=SECOND_COMMENT)
    assert refusal(answer(world, never)) == ("invalid_input", None, ())
    first = replace(ANSWER, after=0)
    assert refusal(answer(world, first)) == ("invalid_input", None, ())
    assert len(on(world)[0].lines) == 2


def test_a_line_is_saved_with_the_change_it_answers_with(world: World) -> None:
    run(world.comments.add(ASKED))
    edit = replace(
        change(WritePart(ONE, 1, {"md": "Rye bread"})), by=RUN, comment_line=ANSWER
    )
    assert done(run(world.store.save(edit))).version == 2
    assert run(world.store.save(edit)) == done(run(world.store.save(edit)))
    lines = on(world)[0].lines
    assert [(line.number, line.landed_in) for line in lines] == [(1, None), (2, 2)]


def test_a_line_that_can_t_be_saved_stops_the_change(world: World) -> None:
    run(world.comments.add(ASKED))
    answer(world)
    before = world.now()
    edit = change(WritePart(ONE, 1, {"md": "Rye bread"}))
    late = replace(edit, comment_line=replace(ANSWER, text="White."))
    assert refusal(run(world.store.save(late)))[:2] == ("conflict", "comment_moved")
    assert world.now() == before
    # A comment on another artifact is no comment on this one.
    other = "a-00000000000b"
    run(world.store.make(new(artifact_id=other)))
    elsewhere = replace(edit, artifact_id=other, edits=(), comment_line=ANSWER)
    assert refusal(run(world.store.save(elsewhere)))[0] == "invalid_input"


def test_a_line_with_a_change_that_changed_nothing_landed_nowhere(world: World) -> None:
    run(world.comments.add(ASKED))
    done(run(world.store.save(replace(change(), comment_line=ANSWER))))
    assert on(world)[0].lines[-1].landed_in is None
    clash = WritePart(ONE, 1, {"md": "x"})
    world.saved(WritePart(ONE, 1, {"md": "Rolls"}))
    assert refusal(world.change(clash))[:2] == CONFLICT


def test_private_and_outside_words_mark_the_artifact(world: World) -> None:
    run(world.comments.add(replace(ASKED, outside=True)))
    assert (world.now().head.outside, world.now().head.private) == (True, False)
    marked = run(world.comments.add_line(ANSWER, RUN, "private_run", False))
    assert marked is None
    assert world.now().head.private


def test_a_private_artifact_s_comments_are_as_if_never_made(world: World) -> None:
    run(world.comments.add(replace(ASKED, asker="private_run")))
    hidden = refusal(answer(world))
    assert hidden == ("invalid_input", None, ())
    # Even the words of the two answers are the same, but for the id.
    never = replace(ANSWER, comment_id=SECOND_COMMENT)
    assert failure_of(answer(world)) == replace(
        failure_of(answer(world, never)),
        message=f"There is no comment {FIRST_COMMENT}.",
    )
    again = replace(ASKED, comment_id=SECOND_COMMENT, asker="run", by=RUN)
    assert refusal(run(world.comments.add(again))) == hidden


def test_a_deleted_artifact_takes_no_comment(world: World) -> None:
    run(world.comments.add(ASKED))
    before = on(world)
    run(world.store.delete(ARTIFACT, YOU, "you"))
    deleted = ("conflict", "deleted", ())
    assert refusal(answer(world)) == deleted
    second = replace(ASKED, comment_id=SECOND_COMMENT)
    assert refusal(run(world.comments.add(second))) == deleted
    assert on(world) == before
    run(world.store.empty(ARTIFACT, YOU))
    assert on(world) == ()


def test_a_line_added_again_after_an_answer_came_is_no_second_one(world: World) -> None:
    run(world.comments.add(ASKED))
    answer(world)
    more = NewCommentLine(FIRST_COMMENT, 2, "waiting", "And jam?")
    assert run(world.comments.add_line(more, YOU, "you", False)) is None
    before = on(world)
    assert answer(world) is None
    assert on(world) == before
    other = replace(ANSWER, text="White.")
    assert refusal(answer(world, other))[:2] == ("conflict", "comment_moved")


def test_a_comment_added_again_still_leaves_its_marks(world: World) -> None:
    run(world.comments.add(ASKED))
    again = replace(ASKED, asker="private_run", outside=True)
    assert run(world.comments.add(again)) is None
    assert (world.now().head.private, world.now().head.outside) == (True, True)


def test_a_line_has_one_of_the_states(world: World) -> None:
    run(world.comments.add(ASKED))
    odd = replace(ANSWER, state=cast(CommentState, "maybe"))
    assert refusal(answer(world, odd))[0] == "invalid_input"


def waiting(world: World) -> list[str]:
    comments = run(world.comments.waiting())
    assert isinstance(comments, tuple), comments
    return [comment.comment_id for comment in comments]


def in_chat(world: World, session_id: str) -> list[str]:
    comments = run(world.comments.in_chat(session_id))
    assert isinstance(comments, tuple), comments
    return [comment.comment_id for comment in comments]


def later(world: World) -> None:
    world.clock.wall += timedelta(seconds=1)


def test_one_comment_is_given_by_its_id(world: World) -> None:
    run(world.comments.add(ASKED))
    assert run(world.comments.get(FIRST_COMMENT)) == on(world)[0]
    assert run(world.comments.get(SECOND_COMMENT)) is None


def test_the_waiting_ones_come_in_the_order_of_their_newest_lines(
    world: World,
) -> None:
    run(world.comments.add(ASKED))
    later(world)
    run(world.comments.add(replace(ASKED, comment_id=SECOND_COMMENT)))
    assert waiting(world) == [FIRST_COMMENT, SECOND_COMMENT]
    later(world)
    answer(world)
    assert waiting(world) == [SECOND_COMMENT]
    later(world)
    reply = NewCommentLine(FIRST_COMMENT, 2, "waiting", "Not rye.")
    assert run(world.comments.add_line(reply, YOU, "you", False)) is None
    assert waiting(world) == [SECOND_COMMENT, FIRST_COMMENT]


def test_a_chat_gives_only_its_own_comments_oldest_first(world: World) -> None:
    run(world.comments.add(ASKED))
    later(world)
    run(world.comments.add(replace(ASKED, comment_id=SECOND_COMMENT)))
    elsewhere = replace(ASKED, comment_id="c-000000000003", session_id="s-dinner")
    run(world.comments.add(elsewhere))
    answer(world)
    assert in_chat(world, "s-lunch") == [FIRST_COMMENT, SECOND_COMMENT]
    assert in_chat(world, "s-none") == []


def test_comments_go_and_come_back_with_a_deleted_artifact(world: World) -> None:
    run(world.comments.add(ASKED))
    assert run(world.store.delete(ARTIFACT, YOU, "you")) is None
    assert (waiting(world), in_chat(world, "s-lunch")) == ([], [])
    assert run(world.store.bring_back(ARTIFACT, YOU, "you")) is None
    assert waiting(world) == [FIRST_COMMENT]
    assert in_chat(world, "s-lunch") == [FIRST_COMMENT]


def test_the_mark_differs_after_each_new_line_and_only_then(world: World) -> None:
    marks = [run(world.comments.mark())]

    def marked() -> None:
        marks.append(run(world.comments.mark()))

    assert run(world.comments.add(ASKED)) is None
    marked()
    assert answer(world) is None
    marked()
    undone = NewCommentLine(FIRST_COMMENT, 2, "undone", "")
    assert run(world.comments.add_line(undone, YOU, "you", False)) is None
    marked()
    assert all(isinstance(mark, str) for mark in marks), marks
    assert len(set(marks)) == 4
    assert run(world.comments.mark()) == marks[-1]
