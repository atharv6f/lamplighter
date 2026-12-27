"""Which of your accounts your own words name, and which they only seem to."""

import pytest

from lamplighter.core import Account
from lamplighter.core.account_named import account_called, named_accounts

WORK = Account("gmail2", "gmail", "Gmail", "Work", "sam@halyard.example")
HOME = Account("gmail", "gmail", "Gmail", "Personal", "jo@larkspur.example")
BOTH = (HOME, WORK)


@pytest.mark.parametrize(
    "text",
    [
        "Send it from my Work account.",
        "Draft a reply from work",
        "Look in the work inbox for the invoice",
        "Use Work, please",
        "Send it as sam@halyard.example",
        "Is there anything new for SAM@HALYARD.EXAMPLE?",
        "Put it on my Work Google calendar",
    ],
)
def test_words_that_can_mean_nothing_else_name_an_account(text: str) -> None:
    assert named_accounts(text, BOTH, "surely") == (WORK,)


@pytest.mark.parametrize(
    "text",
    [
        "Draft a mail to Lee about work",
        "I'm at work, tell Lee I'm late",
        "Find the homework mail",
        "Send it, but not from my Work account",
        "Never use Work.",
        "Write to someone@sam@halyard.example.net",
        "Work from home tomorrow",
        "",
    ],
)
def test_words_about_something_else_name_none(text: str) -> None:
    assert named_accounts(text, BOTH, "surely") == ()


def test_words_that_may_only_say_what_a_mail_is_about_need_the_model_too() -> None:
    text = "Answer the work mail from Lee"
    assert named_accounts(text, BOTH, "surely") == ()
    assert named_accounts(text, BOTH, "maybe") == (WORK,)


def test_a_personal_account_is_called_private_too() -> None:
    assert named_accounts("Use my private account", BOTH, "surely") == (HOME,)


def test_two_accounts_may_be_named_at_once() -> None:
    text = "Look in my work inbox and in my personal inbox"
    assert named_accounts(text, BOTH, "surely") == BOTH


def test_a_name_is_read_as_it_is_written_and_never_as_a_pattern() -> None:
    odd = Account("slack", "slack", "Slack", "A.b (c+", None)
    assert named_accounts("Post it from A.b (c+.", (odd,), "surely") == (odd,)
    assert named_accounts("Post it from Axb (cc.", (odd,), "surely") == ()


def test_a_model_calls_an_account_by_its_name_or_its_address() -> None:
    assert account_called(" work ", BOTH) == WORK
    assert account_called("JO@larkspur.example", BOTH) == HOME
    assert account_called("gmail2", BOTH) is None


@pytest.mark.parametrize("text", ["Work", "work.", "My Work account", "the work one!"])
def test_a_name_alone_answers_which_account(text: str) -> None:
    assert named_accounts(text, BOTH, "surely") == (WORK,)


def test_the_name_of_a_workspace_counts_only_as_your_own_name_for_it_does() -> None:
    # Someone else chose it, and it may be any common word.
    notes = Account("slack", "slack", "Slack", "Team", "Notes")
    assert named_accounts("Draft my meeting notes for Lee", (notes,), "surely") == ()
    assert named_accounts("Post it from Notes.", (notes,), "surely") == (notes,)


def test_a_model_calls_an_account_as_it_was_shown() -> None:
    for said in ("Work (sam@halyard.example)", "Gmail: Work"):
        assert account_called(said, BOTH) == WORK
