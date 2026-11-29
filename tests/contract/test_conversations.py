"""The promises of the conversations port, checked on every adapter."""

import asyncio
from collections.abc import Coroutine
from typing import Any

import pytest

from lamplighter.ports import Conversations, Failure
from tests.contract.stores import Stores


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


@pytest.fixture
def conversations(stores: Stores) -> Conversations:
    return stores.conversations()


def test_a_conversation_never_set_has_no_session(conversations: Conversations) -> None:
    assert run(conversations.current("telegram", "c:1")) is None


def test_the_last_session_set_is_the_current_one(
    conversations: Conversations,
) -> None:
    assert run(conversations.set_current("telegram", "c:1", "sess-a")) is None
    assert run(conversations.current("telegram", "c:1")) == "sess-a"
    assert run(conversations.set_current("telegram", "c:1", "sess-b")) is None
    assert run(conversations.current("telegram", "c:1")) == "sess-b"


def test_setting_the_session_a_pair_has_changes_nothing(
    conversations: Conversations,
) -> None:
    for _ in range(2):
        assert run(conversations.set_current("telegram", "c:1", "sess-a")) is None
    assert run(conversations.current("telegram", "c:1")) == "sess-a"


def test_each_pair_has_its_own_session(conversations: Conversations) -> None:
    run(conversations.set_current("telegram", "c:1", "sess-a"))
    run(conversations.set_current("telegram", "c:2", "sess-b"))
    run(conversations.set_current("terminal", "c:1", "sess-c"))
    assert run(conversations.current("telegram", "c:1")) == "sess-a"
    assert run(conversations.current("telegram", "c:2")) == "sess-b"
    assert run(conversations.current("terminal", "c:1")) == "sess-c"


@pytest.mark.parametrize(
    ("channel", "conversation", "session_id"),
    [
        ("Telegram", "c:1", "sess-a"),
        ("telegram", "", "sess-a"),
        ("telegram", "c" * 257, "sess-a"),
        ("telegram", "c:1", "-sess"),
    ],
    ids=["channel", "empty conversation", "long conversation", "session id"],
)
def test_a_value_that_breaks_its_rule_is_refused_and_nothing_is_written(
    conversations: Conversations, channel: str, conversation: str, session_id: str
) -> None:
    found = run(conversations.set_current(channel, conversation, session_id))
    assert isinstance(found, Failure) and found.kind == "invalid_input"
    assert run(conversations.current("telegram", "c:1")) is None


def test_a_lookup_that_breaks_a_rule_is_refused(conversations: Conversations) -> None:
    found = run(conversations.current("Telegram", "c:1"))
    assert isinstance(found, Failure) and found.kind == "invalid_input"
