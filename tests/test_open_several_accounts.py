"""Opening an app opens each account of it, and says whose they are."""

import asyncio
from collections.abc import Sequence
from dataclasses import replace

from lamplighter.core import Account
from lamplighter.core.connector_grant import GrantedSet
from lamplighter.core.open_account import (
    WithOpenings,
    open_answer,
    open_entry,
    request_tools,
    run_entries,
)
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import ToolEntry, ToolResult
from tests.test_account_step import BOTH, HOME, WORK, TwoMailboxes, spec_of
from tests.test_connector_loading import asking

LISTED = TwoMailboxes().list_tools()


def opened(spec: RunSpec, listed: Sequence[ToolEntry] = LISTED) -> str:
    """Give the answer of the tool that opens Gmail."""
    answer = open_answer("gmail", spec, asking(), listed)
    assert not answer.is_error, answer.text
    return answer.text


def test_an_opening_says_whose_each_account_is_and_tells_a_shared_tool_once() -> None:
    text = opened(BOTH)
    assert (
        "The user's Gmail accounts are Personal (jo@larkspur.example),"
        " Work (sam@halyard.example)." in text
    )
    # The tool goes by the app's name, whichever account it is used in.
    assert text.count("Find mail.") == 1
    assert "gmail__find" in text and "gmail2__" not in text
    assert "Used only when the user names it" not in text


def test_with_one_account_nothing_is_said_of_accounts() -> None:
    assert "accounts are" not in opened(spec_of(HOME))
    # The one there is may still wait to be named.
    named = replace(HOME, use="named")
    assert (
        "Used only when the user names it: Personal (jo@larkspur.example)."
        in opened(spec_of(named))
    )


def test_a_tool_that_differs_in_one_account_says_which() -> None:
    changed = tuple(
        replace(entry, spec=replace(entry.spec, description="Find mail and chats."))
        if entry.spec.name == "gmail2__find"
        else entry
        for entry in LISTED
    )
    text = opened(BOTH, changed)
    assert "Find mail." in text and "In Work: Find mail and chats." in text


def test_the_tool_that_opens_an_app_says_whether_it_has_more_accounts_than_one() -> (
    None
):
    both = open_entry(BOTH.connector_sets, LISTED).spec
    one = open_entry(spec_of(HOME).connector_sets, LISTED).spec
    assert both.name == one.name == "open_gmail"
    assert "Gmail accounts, so you can use their tools." in both.description
    assert "Gmail account, so you can use its tools." in one.description


def test_a_job_s_tools_say_whose_they_are_only_where_an_app_has_two() -> None:
    def told(*accounts: Account) -> dict[str, str]:
        spec = spec_of(*accounts)
        names = frozenset(each.name for each in spec.connector_sets)
        spec = replace(spec, preloaded_sets=names)
        listed = request_tools(run_entries(LISTED, spec, names), spec)
        return {tool.name: tool.description for tool in listed}

    both = told(HOME, WORK)
    assert both["gmail__find"] == "In Personal (jo@larkspur.example): Find mail."
    assert both["gmail2__find"] == "In Work (sam@halyard.example): Find mail."
    assert told(HOME)["gmail__find"] == "Find mail."


class _Reaching(TwoMailboxes):
    """The mailboxes, each asked at its opening for what it reaches."""

    async def call(
        self, name: str, arguments: object, confirmed: str | None = None
    ) -> ToolResult:
        del arguments, confirmed
        self.done.append((name, {}))
        return ToolResult(f"found by {name}", is_error=False, effect="none")


def test_an_account_you_must_name_is_not_looked_in_at_the_opening() -> None:
    named = replace(WORK, use="named")
    sets = tuple(
        GrantedSet(
            each.name, each.about, each.tools, each.whose, f"{each.whose.id}__find"
        )
        for each in spec_of(HOME, named).connector_sets
    )
    spec = replace(BOTH, connector_sets=sets)
    mailboxes = _Reaching()
    answer = asyncio.run(
        WithOpenings(mailboxes, spec, asking(), LISTED).call("open_gmail", {})
    )
    assert isinstance(answer, ToolResult)
    assert [name for name, _ in mailboxes.done] == ["gmail__find"]
    assert "Personal: " in answer.text and "Work: " not in answer.text


def test_a_tool_only_another_account_has_says_which() -> None:
    changed = [each for each in LISTED if each.spec.name != "gmail__draft"]
    sets = spec_of(HOME, WORK, never=["gmail__draft"])
    assert "In Work: Draft a mail." in opened(sets, changed)
