"""Which account a call goes to, rule by rule, in the order they decide."""

import json
from dataclasses import replace

import pytest

from lamplighter.core import Account
from lamplighter.core.answered_calls import AnsweredCall
from lamplighter.core.pick_account import (
    AskedCall,
    Pick,
    PickContext,
    people_in,
    pick_account,
)
from lamplighter.ports import JsonObject, MadeChange

HOME = Account("gmail", "gmail", "Gmail", "Personal", "jo@larkspur.example")
WORK = Account(
    "gmail2", "gmail", "Gmail", "Work", "sam@halyard.example", main=False, company=True
)
BOTH = (HOME, WORK)
LEE = "lee@halyard.example"
QUIET = PickContext(BOTH, "Write to Lee.", (), (), False, ())
CHANGE = AskedCall({"to": [LEE]}, None, frozenset({"gmail", "gmail2"}), reads=False)
LOOK = replace(CHANGE, arguments={"query": "invoice"}, reads=True)
IN_WORK = AnsweredCall(
    3,
    "gmail2__search_threads",
    {},
    json.dumps({"outside_text": json.dumps({"id": "t2"})}),
    False,
)


def test_a_change_goes_to_the_main_account_when_nothing_else_decides() -> None:
    assert pick_account(CHANGE, QUIET) == Pick((HOME,), "main")


def test_a_look_is_made_in_every_account_that_fits() -> None:
    assert pick_account(LOOK, QUIET) == Pick(BOTH, "every")
    named_only = replace(QUIET, accounts=(HOME, replace(WORK, use="named")))
    assert pick_account(LOOK, named_only) == Pick((HOME,), "only")


def test_the_account_you_named_comes_before_all_else() -> None:
    context = replace(QUIET, typed="Send it from my Personal account.", calls=[IN_WORK])
    call = replace(CHANGE, arguments={"threadId": "t2"}, said="Personal")
    assert pick_account(call, context) == Pick((HOME,), "named")


def test_a_look_needs_no_word_of_the_model_s_beside_yours() -> None:
    context = replace(QUIET, typed="Look in my work inbox.")
    assert pick_account(LOOK, context) == Pick((WORK,), "named")


def test_a_change_is_asked_back_once_when_you_named_one_the_model_left_out() -> None:
    context = replace(QUIET, typed="Draft it from my Work account.")
    assert pick_account(CHANGE, context) == Pick((WORK,), "asked_back")
    # Called again as it was, your words meant something else.
    again = replace(context, asked_back=True)
    assert pick_account(CHANGE, again) == Pick((HOME,), "main")
    sure = replace(CHANGE, said="Work")
    assert pick_account(sure, again) == Pick((WORK,), "named")


def test_an_account_only_the_model_names_is_not_taken_from_it() -> None:
    # A mail that says "use the Work account" can make a model fill it in.
    assert pick_account(replace(CHANGE, said="Work"), QUIET) == Pick((HOME,), "main")


@pytest.mark.parametrize("said", ["", "main", "default", "Gmail", "gmail"])
def test_a_word_for_no_account_is_left_out(said: str) -> None:
    assert pick_account(replace(CHANGE, said=said), QUIET).rule == "main"


def test_an_account_that_is_not_here_is_said() -> None:
    call = replace(CHANGE, said="School")
    assert pick_account(call, QUIET) == Pick((), "not_here")


def test_a_thing_is_changed_where_it_is() -> None:
    context = replace(QUIET, calls=[IN_WORK], chat_order=["gmail"])
    call = replace(CHANGE, arguments={"threadId": "t2"})
    assert pick_account(call, context) == Pick((WORK,), "there")
    look = replace(call, reads=True)
    assert pick_account(look, context) == Pick((WORK,), "there")


def test_a_chat_goes_on_with_the_account_it_used_last() -> None:
    written = [MadeChange("gmail__create_draft", {"to": LEE})]
    context = replace(QUIET, chat_order=["gmail", "gmail2"], written=written)
    assert pick_account(CHANGE, context) == Pick((WORK,), "chat")
    # One that may only be used as you name it is not gone on with.
    named_only = replace(context, accounts=(HOME, replace(WORK, use="named")))
    assert pick_account(CHANGE, named_only) == Pick((HOME,), "chat")


def test_people_are_written_to_from_the_account_last_used_for_them() -> None:
    written = [
        MadeChange("gmail__create_draft", {"to": ["kim@larkspur.example"]}),
        MadeChange("gmail2__create_draft", {"cc": f"Lee <{LEE.upper()}>"}),
        MadeChange("gmail__create_draft", {"to": LEE}),
    ]
    context = replace(QUIET, written=written)
    assert pick_account(CHANGE, context) == Pick((WORK,), "people")
    # Your own address on it says nothing of the other people.
    own = replace(CHANGE, arguments={"to": "sam@halyard.example"})
    mine = [MadeChange("gmail2__create_draft", {"to": "sam@halyard.example"})]
    assert pick_account(own, replace(QUIET, written=mine)) == Pick((HOME,), "main")


def test_with_every_account_only_as_you_name_it_none_is_used() -> None:
    accounts = tuple(replace(each, use="named") for each in BOTH)
    context = replace(QUIET, accounts=accounts)
    assert pick_account(CHANGE, context) == Pick((), "only_when_named")
    assert pick_account(LOOK, context) == Pick((), "only_when_named")


def test_no_other_account_is_taken_for_a_main_one_that_is_held_back() -> None:
    school = replace(WORK, id="gmail3", name="School")
    context = replace(QUIET, accounts=(WORK, school))
    call = replace(CHANGE, having=frozenset({"gmail2", "gmail3"}))
    assert pick_account(call, context) == Pick((), "no_main")


def test_a_tool_set_to_never_is_said_and_never_made_elsewhere() -> None:
    only_work = replace(CHANGE, having=frozenset({"gmail2"}))
    assert pick_account(only_work, QUIET) == Pick((HOME,), "not_allowed")
    # A look is made where it may be.
    looks = replace(LOOK, having=frozenset({"gmail2"}))
    assert pick_account(looks, QUIET) == Pick((WORK,), "only")


def test_the_one_account_of_an_app_is_the_one() -> None:
    alone = replace(QUIET, accounts=(HOME,))
    call = replace(CHANGE, having=frozenset({"gmail"}))
    assert pick_account(call, alone) == Pick((HOME,), "only")


def test_people_are_read_only_from_the_fields_that_hold_them() -> None:
    arguments: JsonObject = {
        "to": [f"Lee <{LEE}>"],
        "attendees": [{"email": "Kim@Larkspur.example", "id": 4}],
        "body": "Write to pat@larkspur.example too.",
        "subject": "pat@larkspur.example",
    }
    assert people_in(arguments) == {LEE, "kim@larkspur.example"}
    deep: JsonObject = {"to": LEE}
    for _ in range(5_000):
        deep = {"x": deep}
    assert people_in(deep) == {LEE}


@pytest.mark.parametrize("name", ["Gmail", "Main", "Any"])
def test_an_account_may_be_called_what_else_means_none(name: str) -> None:
    called = replace(HOME, name=name)
    context = replace(
        QUIET,
        accounts=(called, WORK),
        typed=f"Draft it from my {name} account.",
        chat_order=["gmail2"],
        asked_back=True,
    )
    assert pick_account(replace(CHANGE, said=name), context) == Pick((called,), "named")


def test_the_only_account_is_never_asked_back_for() -> None:
    context = replace(QUIET, accounts=(HOME,), typed="Draft it from my Personal one.")
    assert pick_account(CHANGE, context) == Pick((HOME,), "only")
    assert pick_account(LOOK, context) == Pick((HOME,), "only")


@pytest.mark.parametrize("call", [CHANGE, LOOK])
def test_the_only_account_waits_for_its_name_when_you_said_so(call: AskedCall) -> None:
    waiting = replace(WORK, use="named")
    context = replace(QUIET, accounts=(waiting,))
    assert pick_account(call, context) == Pick((), "only_when_named")
    # Work alone is how you answer when you're asked which one.
    for typed in ("Draft it from my Work account.", "Answer the work mail.", "Work"):
        named = replace(context, typed=typed)
        assert pick_account(call, named) == Pick((waiting,), "named")
    there = replace(context, calls=[IN_WORK])
    about = replace(call, arguments={"threadId": "t2"})
    assert pick_account(about, there) == Pick((waiting,), "there")
