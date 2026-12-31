"""What a model thinks now: the end of it, by session and by comment."""

from lamplighter.app.link.live_thinking import (
    MOST_CHARS,
    LiveComments,
    LiveThought,
    LiveThoughts,
)
from lamplighter.core import ModelThinking
from lamplighter.core.link import marked
from lamplighter.ports import owner_records as records

SINCE = "2026-12-09T22:15:04.000000Z"
UNTIL = "2026-12-09T22:15:09.000000Z"


def thought(text: str, until: str | None) -> records.ThoughtSoFar:
    return records.ThoughtSoFar(text=marked(text, "model"), since=SINCE, until=until)


def thinks(
    text: str, session: str = "sess-a", until: str | None = None
) -> ModelThinking:
    return ModelThinking(session, "run-a", 1, text, SINCE, until)


def test_each_session_keeps_its_newest_thought_and_each_change_is_told() -> None:
    moved: list[int] = []
    thoughts = LiveThoughts(lambda: {"sess-a"}, lambda: moved.append(1))
    thoughts.think(thinks("Made"))
    thoughts.think(thinks("Made up", until=UNTIL))
    assert len(moved) == 2
    sent = thought("Made up", UNTIL)
    assert thoughts.now() == {"sess-a": LiveThought("run-a", 1, sent)}


def test_only_the_end_of_a_long_thought_is_sent() -> None:
    thoughts = LiveThoughts(lambda: {"sess-a"}, lambda: None)
    thoughts.think(thinks("w" * MOST_CHARS))
    assert not thoughts.now()["sess-a"].thinking.text.cut
    thoughts.think(thinks("w" * MOST_CHARS + "\nthe end"))
    text = thoughts.now()["sess-a"].thinking.text
    assert text.cut and len(text.text) == MOST_CHARS
    assert text.text.endswith("w\nthe end")
    # The marks count from the start of what is sent.
    assert [mark.start for mark in text.unseen] == [MOST_CHARS - 8]


def test_a_session_no_lane_carries_is_not_held_and_is_forgotten() -> None:
    carried = {"sess-a"}
    moved: list[int] = []
    thoughts = LiveThoughts(lambda: carried, lambda: moved.append(1))
    thoughts.think(thinks("Made up", "sess-helper"))
    assert moved == [] and thoughts.now() == {}
    thoughts.think(thinks("Made up"))
    carried.clear()
    assert thoughts.now() == {}


def test_the_work_on_a_comment_begins_with_its_first_turn_and_ends_once() -> None:
    moved: list[int] = []
    comments = LiveComments(lambda: moved.append(1))
    comments.watch("c-1", SINCE)
    [observer] = comments.watch("c-1", UNTIL).thinking
    observer(thinks("Made up"))
    thinking = thought("Made up", None)
    work = records.CommentWork(since=SINCE, thinking=thinking, steps=())
    assert comments.now() == {"c-1": work}
    comments.ended("c-1")
    comments.ended("c-1")
    assert comments.now() == {}
    assert len(moved) == 3
