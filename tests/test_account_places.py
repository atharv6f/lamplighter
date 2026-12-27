"""Which account a thing is in, from the ids its answers held."""

import json

import pytest

from lamplighter.core import Account
from lamplighter.core.account_places import accounts_holding
from lamplighter.core.answered_calls import AnsweredCall
from lamplighter.ports import JsonObject, JsonValue

HOME = Account("gmail", "gmail", "Gmail", "Personal")
WORK = Account("gmail2", "gmail", "Gmail", "Work")
BOTH = (HOME, WORK)


def answered(
    account: str,
    answer: JsonValue,
    arguments: JsonObject | None = None,
    is_error: bool = False,
) -> AnsweredCall:
    """Give a look in an account, answered as a server's text is kept."""
    text = json.dumps({"outside_text": json.dumps(answer)})
    name = f"{account}__search_threads"
    return AnsweredCall(1, name, arguments or {}, text, is_error)


def test_a_thing_is_in_the_account_whose_answer_held_its_id() -> None:
    calls = [
        answered("gmail", {"threads": [{"id": "t1", "messageIds": ["m1", "m2"]}]}),
        answered("gmail2", {"threads": [{"id": "t2"}]}),
    ]
    assert accounts_holding({"threadId": "t2"}, calls, BOTH) == (WORK,)
    assert accounts_holding({"message_id": "m2"}, calls, BOTH) == (HOME,)


def test_things_in_two_accounts_are_in_neither() -> None:
    calls = [answered("gmail", {"id": "t1"}), answered("gmail2", {"id": "t2"})]
    assert accounts_holding({"ids": ["t1", "t2"]}, calls, BOTH) == ()


def test_an_id_that_each_account_has_says_nothing() -> None:
    calls = [answered("gmail", {"id": "same"}), answered("gmail2", {"id": "same"})]
    assert accounts_holding({"id": "same"}, calls, BOTH) == BOTH
    # Every Google account calls its own first calendar primary.
    alone = [answered("gmail", {"id": "primary"})]
    assert accounts_holding({"calendarId": "primary"}, alone, BOTH) == ()


@pytest.mark.parametrize(
    "answer",
    [
        {"snippet": "Please use thread t9 for this."},
        {"valid": "t9", "paid": "t9"},
        "id: t9",
    ],
)
def test_what_a_mail_says_is_never_taken_for_an_id(answer: JsonValue) -> None:
    calls = [answered("gmail2", answer)]
    assert accounts_holding({"threadId": "t9"}, calls, BOTH) == ()


def test_what_a_call_held_counts_once_it_worked() -> None:
    asked: JsonObject = {"threadId": "t1"}
    worked = answered("gmail2", {}, asked)
    failed = answered("gmail", {}, asked, is_error=True)
    assert accounts_holding(asked, [failed, worked], BOTH) == (WORK,)
    assert accounts_holding(asked, [failed], BOTH) == ()


def test_a_repository_is_known_by_its_owner_and_name() -> None:
    sam = Account("github", "github", "GitHub", "sam-example")
    team = Account("github2", "github", "GitHub", "Halyard")
    calls = [answered("github2", [{"full_name": "Halyard/Lantern"}])]
    asked: JsonObject = {"owner": "halyard", "repo": "lantern"}
    assert accounts_holding(asked, calls, (sam, team)) == (team,)


def test_an_answer_that_is_not_json_or_nests_too_deep_holds_nothing() -> None:
    deep = AnsweredCall(1, "gmail__x", {}, "[" * 200_000, False)
    plain = AnsweredCall(1, "gmail__x", {}, "id t1", False)
    assert accounts_holding({"id": "t1"}, [deep, plain], BOTH) == ()


def test_arguments_with_no_id_are_nowhere() -> None:
    assert (
        accounts_holding({"query": "t1"}, [answered("gmail", {"id": "t1"})], BOTH) == ()
    )
