"""The holder of the replies being written: the newest text of each session."""

from lamplighter.app.link.live_replies import LiveReplies, LiveReply
from lamplighter.core import ModelWriting
from lamplighter.core.link import marked, marked_up_to_limit
from lamplighter.ports.owner_link import TEXT_CHARS


def live(run: str, step: int, text: str) -> LiveReply:
    return LiveReply(run=run, step=step, text=marked(text, "model"))


def holder(carried: set[str], moved: list[int] | None = None) -> LiveReplies:
    """A holder whose lanes carry `carried`, a set the test may change."""
    told = [] if moved is None else moved
    return LiveReplies(lambda: carried, lambda: told.append(1))


def test_each_session_keeps_only_its_newest_text_and_each_change_is_told() -> None:
    moved: list[int] = []
    replies = holder({"sess-a", "sess-b"}, moved)
    replies.write(ModelWriting("sess-a", "run-a", 1, ""))
    replies.write(ModelWriting("sess-a", "run-a", 1, "Made\nup"))
    replies.write(ModelWriting("sess-b", "run-b", 3, "Up"))
    assert len(moved) == 3
    assert replies.now() == {
        "sess-a": live("run-a", 1, "Made\nup"),
        "sess-b": live("run-b", 3, "Up"),
    }


def test_a_new_call_starts_its_text_afresh() -> None:
    replies = holder({"sess-a"})
    replies.write(ModelWriting("sess-a", "run-a", 1, "Made up first call."))
    replies.write(ModelWriting("sess-a", "run-a", 2, ""))
    assert replies.now() == {"sess-a": live("run-a", 2, "")}


def test_a_session_no_lane_carries_is_forgotten() -> None:
    carried = {"sess-a", "sess-b"}
    replies = holder(carried)
    replies.write(ModelWriting("sess-a", "run-a", 1, "Made up."))
    replies.write(ModelWriting("sess-b", "run-b", 1, "Made up."))
    carried.discard("sess-a")
    assert replies.now() == {"sess-b": live("run-b", 1, "Made up.")}
    # Forgotten for good: carried again, it has written nothing yet.
    carried.add("sess-a")
    assert replies.now() == {"sess-b": live("run-b", 1, "Made up.")}


def test_a_helper_inside_its_parents_turn_is_never_held_nor_told() -> None:
    # A helper's run is made inside its parent's turn: the lane carries the
    # parent, so the helper's growing text is not marked at each piece.
    moved: list[int] = []
    replies = holder({"sess-parent"}, moved)
    for text in ("", "Made", "Made up"):
        replies.write(ModelWriting("sess-helper", "run-h", 1, text))
    assert moved == []
    assert replies.now() == {}


def test_a_text_past_the_limit_is_cut_and_then_tells_no_more_changes() -> None:
    moved: list[int] = []
    replies = holder({"sess-a"}, moved)
    text = "w" * (TEXT_CHARS - 3)
    replies.write(ModelWriting("sess-a", "run-a", 1, text))
    text += "\tmore"
    replies.write(ModelWriting("sess-a", "run-a", 1, text))
    held = replies.now()["sess-a"].text
    assert held == marked_up_to_limit(text, "model", None)
    assert held.cut
    replies.write(ModelWriting("sess-a", "run-a", 1, text + " and on"))
    assert len(moved) == 2
