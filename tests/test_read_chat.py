"""The `read_chat` tool: which turns it gives, and to whom."""

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.adapters.sqlite import SqliteDeletedStore
from lamplighter.app.read_chat import (
    NO_SUCH_CHAT,
    PAGE_CHARS,
    STEP_OF_WHICH,
    ReadChat,
)
from lamplighter.core.things import UNREADABLE
from lamplighter.ports import (
    Asker,
    Event,
    Failure,
    JsonValue,
    NewEvent,
    ToolResult,
    saved_json,
)
from tests.run_history import History, call
from tests.sqlite.helpers import opened

CHAT = "sess-a"
FOLDER = TemporaryDirectory()
NONE_DELETED = SqliteDeletedStore(opened(Path(FOLDER.name) / "state.db"))
SEARCH = call("s1", "web_search", query="tea")


class UnreadLog(InMemoryEventLog):
    """A log whose store fails, with words that name what it holds."""

    async def read(
        self, session_id: str, after_seq: int
    ) -> tuple[Event, ...] | Failure:
        """Fail."""
        return Failure("unavailable", "none", f"{session_id} can't be read.", "log")


def saved(history: History) -> InMemoryEventLog:
    log = InMemoryEventLog({}, 200_000)
    events = [
        NewEvent(
            e.type,
            e.v,
            e.payload,
            e.at,
            e.run_id,
            e.step,
            event_id=e.event_id if e.type == "user_message" else None,
        )
        for e in history.events
    ]
    done = asyncio.run(log.append(CHAT, events, 0))
    assert not isinstance(done, Failure), done
    return log


def chat(*turns: tuple[str, str], kept_here: bool = False) -> History:
    history = History()
    for number, (said, reply) in enumerate(turns, start=1):
        history.start(said, f"m{number}", f"run-{number}", kept_here=kept_here)
        history.answered(reply)
    return history


def read(history: History, asker: Asker = "run", **asked: JsonValue) -> ToolResult:
    tool = ReadChat(saved(history), NONE_DELETED, asker)
    got = asyncio.run(tool.call("read_chat", {"chat": CHAT, **asked}))
    assert isinstance(got, ToolResult), got
    assert not got.is_error and got.effect == "none"
    return got


def test_a_short_chat_is_given_to_its_end() -> None:
    got = read(chat(("Tea?", "Green."), ("Milk?", "Oat.")))
    assert got.text == (
        "[Turns 1 to 2 of 2. That is the end.]\n"
        "Turn 1, Thursday 26 November 2026\nUser: Tea?\nYou: Green.\n\n"
        "Turn 2, Thursday 26 November 2026\nUser: Milk?\nYou: Oat."
    )
    assert got.clean


def test_a_long_chat_is_given_a_page_at_a_time() -> None:
    history = chat(*((f"Ask {n}", "y" * 3_900) for n in range(1, 6)))
    first = read(history)
    assert first.text.startswith("[Turns 1 to 3 of 5. Give turn=4 to read on.]\n")
    assert len(first.text) <= PAGE_CHARS + 100
    rest = read(history, turn=4)
    assert rest.text.startswith("[Turns 4 to 5 of 5. That is the end.]\nTurn 4,")
    assert read(history, turn=6).text == "The chat has 5 finished turns."


def test_a_turn_longer_than_a_page_is_given_whole_for_the_harness_to_cut() -> None:
    got = read(chat(("Write it.", "y" * 20_000), ("Thanks.", "Sure.")))
    assert got.text.startswith("[Turns 1 to 1 of 2. Give turn=2 to read on.]")
    assert "y" * 20_000 in got.text


def test_words_are_found_newest_first() -> None:
    history = chat(
        ("The PIN is blue.", "Noted."), ("Lunch?", "Soup."), ("Pin?", "Red, not blue.")
    )
    got = read(history, find='"pin" Blue')
    assert got.text.startswith('2 turns hold all of: "pin" Blue. Newest first.\n\n')
    assert got.text.index("Turn 3,") < got.text.index("Turn 1,")
    assert "Lunch" not in got.text
    # Those that hold the most of the words, when none holds them all.
    some = read(history, find="soup spoon").text
    assert some.startswith("1 turn holds 1 of the 2 words in: soup spoon. Newest first")
    two = read(history, find="pin red ferry").text
    assert two.startswith("1 turn holds 2 of the 3 words") and "Turn 1," not in two
    later = read(history, find="blue", turn=2).text
    assert later.startswith("1 turn holds all of: blue.") and "Turn 1," not in later
    none = read(history, find="ferry")
    assert none.text == "No turn holds: ferry. Try other words for the same thing."
    assert none.clean


def test_only_the_newest_finds_are_given_and_it_says_so() -> None:
    got = read(chat(*(("Tea?", f"Cup {n}.") for n in range(1, 15))), find="tea")
    assert "14 turns hold all of: tea. Newest first, the newest 12 of them." in got.text
    assert "Cup 14." in got.text and "Cup 3." in got.text and "Cup 2." not in got.text


def _with_a_step() -> History:
    history = chat(("Hello.", "Hi."))
    history.start("Find tea.", "m2", "run-2")
    history.step_with(SEARCH)
    history.intent(SEARCH, action_class="read", target="tea")
    page = saved_json({"from": "web_search", "outside_text": "A page on tea."})
    payload: dict[str, JsonValue] = {
        "call_id": SEARCH.id,
        "text": page,
        "is_error": False,
        "tainted": True,
    }
    history.add("tool_result", payload)
    history.answered("Found some.")
    return history


def test_a_step_is_opened_by_its_number() -> None:
    history = _with_a_step()
    assert "read_chat, turn=2, step=1]" in read(history).text
    got = read(history, turn=2, step=1)
    assert got.text == "[Turn 2, step 1: web_search tea]\nA page on tea."
    assert not got.clean
    assert read(history, turn=2, step=2).text == "Turn 2 has 1 step."
    assert read(history, turn=3, step=1).text == "The chat has 2 finished turns."
    assert read(history, step=1).text == STEP_OF_WHICH


def test_each_step_of_a_turn_has_its_own_number() -> None:
    history = chat()
    history.start("Read both.")
    for name in ("tea", "milk"):
        made = call(name, "read_file", path=name)
        history.step_with(made)
        history.intent(made, action_class="read", target=name)
        history.add("tool_result", {"call_id": name, "text": f"On {name}."})
    history.answered()
    assert read(history, turn=1, step=1).text.endswith("read_file tea]\nOn tea.")
    assert read(history, turn=1, step=2).text.endswith("read_file milk]\nOn milk.")


def test_only_turns_from_before_any_outside_text_are_clean() -> None:
    history = _with_a_step()
    assert read(history, find="hello").clean
    assert not read(history, turn=2).clean
    assert not read(history).clean


def test_a_kept_chat_reads_as_none_to_an_ordinary_run() -> None:
    kept_here = chat(("Tea?", "Green."), kept_here=True)
    assert read(kept_here, "run").text == NO_SUCH_CHAT
    assert "Green." in read(kept_here, "kept_run").text


def test_what_was_kept_once_stays_kept() -> None:
    history = chat(("Tea?", "Green."), kept_here=True)
    history.start("Milk?", "m2", "run-2", kept_here=False).answered()
    assert read(history).text == NO_SUCH_CHAT


@pytest.mark.parametrize("chat_id", ["sess-b", "../state", "service"])
def test_an_id_that_is_no_chat_says_only_that(chat_id: str) -> None:
    got = read(chat(("Tea?", "Green.")), chat=chat_id)
    assert (got.text, got.clean) == (NO_SUCH_CHAT, True)


def test_a_log_that_cannot_be_read_says_nothing_of_the_chat() -> None:
    tool = ReadChat(UnreadLog({}, 200_000), NONE_DELETED, "run")
    assert asyncio.run(tool.call("read_chat", {"chat": CHAT})) == UNREADABLE


def test_it_names_the_chat_it_reads_and_changes_nothing() -> None:
    tool = ReadChat(saved(chat(("Tea?", "Green."))), NONE_DELETED, "run")
    (entry,) = tool.list_tools()
    assert entry.action_class == "read" and entry.taints and entry.outside
    assert not entry.outward and not entry.seen_by_others
    assert tool.target("read_chat", {"chat": CHAT}) == "chat:sess-a"
    planned = asyncio.run(tool.plan("read_chat", {"chat": CHAT}))
    assert isinstance(planned, ToolResult) and planned.is_error


def test_what_a_run_still_open_did_is_no_turn_yet() -> None:
    history = chat(("Tea?", "Green."))
    history.start("Milk?", "m2", "run-2")
    assert "Milk" not in read(history).text
