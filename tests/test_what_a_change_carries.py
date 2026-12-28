"""A detail bound for an organization's account is named, and no address is made up."""

import json
from dataclasses import dataclass, field, replace

import pytest

from lamplighter.core import Account
from lamplighter.core.event_types import APPROVAL_ASKED, TOOL_RESULT
from lamplighter.core.policy import CARRIED_OVER, UNKNOWN_ADDRESS, Rule
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import ChangedCall, Failure, JsonObject, ToolCallPart, ToolResult
from tests.test_account_step import (
    HOME,
    LEE,
    OPEN,
    WORK,
    Chat,
    TwoMailboxes,
    asks,
    spec_of,
)
from tests.test_changed_call import in_two_mailboxes

OFFICE = replace(WORK, company=True)
PHONE = "+1 415 555 0132"
MAIL: JsonObject = {"from": "mira@fenwick.example", "text": f"Call me on {PHONE}."}
# A draft in your own account runs, and one in an organization's asks.
COMPANY = Rule("company_account", "ask", tool="gmail2__draft")
SPEC = replace(spec_of(HOME, OFFICE), rules=(COMPANY, *spec_of().rules))


@dataclass
class MailInBoth(TwoMailboxes):
    """Two mailboxes, each with the mail a test puts in it. A ToolProvider."""

    accounts: tuple[Account, ...] = (HOME, OFFICE)
    mail: dict[str, JsonObject] = field(default_factory=dict[str, JsonObject])

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Give the mailbox's mail."""
        del arguments, confirmed
        found = json.dumps(self.mail.get(name.split("__")[0], {}))
        return ToolResult(found, is_error=False, effect="none")


LOOK = asks("find", {})


def draft(arguments: JsonObject, call_id: str = "d1") -> ToolCallPart:
    return asks("draft", arguments, call_id=call_id)


def at_work(arguments: JsonObject, call_id: str = "d1") -> ToolCallPart:
    return asks("draft", arguments, account="Work", call_id=call_id)


def chat_with(
    mail: dict[str, JsonObject],
    text: str,
    *calls: ToolCallPart | tuple[ToolCallPart, ...],
    spec: RunSpec = SPEC,
) -> Chat:
    """Have both mailboxes read, then type the text, whose run makes the calls."""
    chat = Chat(MailInBoth(mail=mail))
    chat.said("Any news?", OPEN, LOOK, spec=spec)
    return chat.said(text, *calls, spec=spec)


def questions(chat: Chat) -> list[JsonObject]:
    return [each.payload for each in chat.events() if each.type == APPROVAL_ASKED]


def refused_by(chat: Chat) -> list[object]:
    results = [each.payload for each in chat.events() if each.type == TOOL_RESULT]
    return [each.get("rule_id") for each in results if each.get("rule_id")]


def test_a_phone_number_from_your_own_mail_is_named_before_work_gets_it() -> None:
    note = at_work({"body": "Mira is on (415) 555-0132."})
    chat = chat_with(
        {"gmail": MAIL}, "Note Mira's number in my Work account.", LOOK, note
    )
    [asked] = questions(chat)
    assert asked["rule_id"] == CARRIED_OVER
    assert "It has the phone number (415) 555-0132 from Gmail: Personal" in str(asked)
    assert chat.tools.done == []


@pytest.mark.parametrize(
    ("mail", "said"),
    [
        ({"gmail": MAIL, "gmail2": MAIL}, "Note Mira's number in my Work account."),
        ({"gmail": MAIL}, f"Note Mira's number in my Work account, {PHONE}."),
        ({}, "Note Mira's number in my Work account."),
    ],
    ids=["work has it already", "you typed it", "no account gave it"],
)
def test_a_detail_that_is_not_carried_over_is_asked_about_as_ever(
    mail: dict[str, JsonObject], said: str
) -> None:
    note = at_work({"body": f"Mira is on {PHONE}."})
    [asked] = questions(chat_with(mail, said, note))
    assert asked["rule_id"] == COMPANY.id


def test_the_other_way_round_nothing_is_said() -> None:
    note = draft({"body": f"Mira is on {PHONE}."})
    chat = chat_with({"gmail2": MAIL}, "Note Mira's number.", note)
    assert questions(chat) == []
    assert [name for name, _ in chat.tools.done] == ["gmail__draft"]
    # Not even when your own account asks before each draft.
    asks_too = replace(
        SPEC, rules=(Rule("mine", "ask", tool="gmail__draft"), *SPEC.rules)
    )
    chat = chat_with({"gmail2": MAIL}, "Note Mira's number.", note, spec=asks_too)
    assert [each["rule_id"] for each in questions(chat)] == ["mine"]


def test_a_second_change_that_carries_a_detail_is_asked_about_alone() -> None:
    two = (
        at_work({"body": "Lunch at noon."}),
        at_work({"body": f"Mira is on {PHONE}."}, "d2"),
    )
    chat = chat_with({"gmail": MAIL}, "Note both in my Work account.", two)
    [asked] = questions(chat)
    assert asked["rule_id"] == COMPANY.id
    assert PHONE not in str(asked)


@pytest.mark.parametrize(
    "arguments",
    [{"to": [LEE]}, {"cc": f"Lee <{LEE}>"}, {"attendees": [{"email": LEE}]}],
    ids=["to", "with a name", "a guest"],
)
def test_an_address_nobody_gave_is_refused(arguments: JsonObject) -> None:
    chat = chat_with({}, "Write to Lee.", draft(arguments))
    assert refused_by(chat) == [UNKNOWN_ADDRESS]
    assert any(LEE in answer for answer in chat.answers())
    assert chat.tools.done == []


@pytest.mark.parametrize(
    ("said", "address"),
    [
        (f"Write to {LEE}.", LEE),
        ("Answer Mira.", "Mira@Fenwick.example"),
        ("Write it to me.", "sam@halyard.example"),
    ],
    ids=["you typed it", "it was read", "it is your own"],
)
def test_an_address_that_was_given_goes_on(said: str, address: str) -> None:
    write = draft({"to": [address]})
    chat = chat_with({"gmail": MAIL}, said, write)
    assert chat.tools.done == [("gmail__draft", {"to": [address]})]


@pytest.mark.parametrize(
    "near", [f"m{LEE}", f"{LEE}.elsewhere.example", f"big.{LEE}", f"{LEE}s"]
)
def test_an_address_inside_another_is_not_the_one_given(near: str) -> None:
    chat = chat_with({}, f"Write to {near}.", draft({"to": LEE}))
    assert refused_by(chat) == [UNKNOWN_ADDRESS]


def test_an_address_in_the_words_of_an_email_is_no_one_it_goes_to() -> None:
    chat = chat_with({}, "Note it.", draft({"body": f"Ask {LEE}."}))
    assert len(chat.tools.done) == 1


def test_an_address_you_put_in_yourself_is_one_you_gave() -> None:
    tools = TwoMailboxes()
    mine = "mira@fenwick.example"
    in_two_mailboxes(tools, ChangedCall(0, {"to": mine}))
    assert tools.done == [("gmail__draft", {"to": mine})]
