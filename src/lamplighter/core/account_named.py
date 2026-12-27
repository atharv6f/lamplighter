"""Which account your own words name, read by fixed rules. Pure.

An account's name is often a common word, such as Work, so the name alone
says nothing: "draft a mail about work" names no account. It counts beside a
word such as account or inbox, or after from, with or via, or as the whole of
your message. An e-mail address counts wherever it stands. The name of a
workspace or a login may be a common word too, so it counts as a name does.
"""

import re
from collections.abc import Sequence
from typing import Literal

from lamplighter.core.accounts import Account

_KIND = r"(?:account|e-?mail|mail|inbox|calendar|workspace|address|one)"
_ENDS = r"\s*(?:please\s*)?(?:[,.;:!?]|$)"
# People also say private for what is called Personal.
_ALSO = {"personal": "private"}
# "Not from Work" says where it isn't.
_DENIED = re.compile(
    r"(?:\bnot|n't|\bnever|\bexcept|\binstead of|\brather than|\bwithout)"
    r"\s+(?:\w+\s+){0,2}$",
    re.IGNORECASE,
)

type Sure = Literal["surely", "maybe"]


def named_accounts(
    text: str, accounts: Sequence[Account], sure: Sure
) -> tuple[Account, ...]:
    """Give each account the text names, in the order given.

    With `maybe`, "the work mail" names Work too: it may only say what a mail
    is about, so it is enough to believe a model that filled Work in. With
    `surely`, the words can hardly mean anything else.
    """
    return tuple(each for each in accounts if _names(text, each, sure))


def account_called(said: str, accounts: Sequence[Account]) -> Account | None:
    """Give the account a model filled in, by any of the forms it was shown."""
    asked = said.strip().casefold()
    return next((each for each in accounts if asked in _written_as(each)), None)


def _written_as(account: Account) -> frozenset[str]:
    # Opening an app shows "Work (sam@...)", and making a job "Gmail: Work".
    forms = {account.name, account.called}
    if account.address is not None:
        forms |= {account.address, f"{account.name} ({account.address})"}
    return frozenset(form.casefold() for form in forms)


def _names(text: str, account: Account, sure: Sure) -> bool:
    address = account.address
    names = [account.name]
    if address is not None and "@" in address:
        if _holds(text, _whole(re.escape(address))):
            return True
    elif address is not None:
        names.append(address)
    return any(_holds(text, form) for name in names for form in _forms(name, sure))


def _forms(name: str, sure: Sure) -> tuple[str, ...]:
    also = _ALSO.get(name.casefold())
    words = [re.escape(name), *([] if also is None else [also])]
    word = rf"(?<![\w-])(?:{'|'.join(words)})(?![\w-])(?:\s+google)?"
    mine = r"(?:my\s+|the\s+)?"
    after = rf"\b(?:from|use|using|with|via|as)\s+{mine}{word}{_ENDS}"
    # The answer to being asked which one.
    alone = rf"\A\W*{mine}{word}(?:\s+{_KIND})?\W*\Z"
    if sure == "maybe":
        of = rf"\b(?:account|mail|inbox|calendar)\s+(?:for|of)\s+{mine}{word}"
        return rf"{word}\s+{_KIND}s?\b", of, after, alone
    into = r"\b(?:from|in|into|on|with|via|use|using|as)"
    sent = rf"\b(?:from|via|use|using|as)\s+{mine}{word}{_ENDS}"
    return rf"{into}\s+{mine}{word}\s+{_KIND}\b", sent, alone


def _whole(address: str) -> str:
    return rf"(?<![\w.@-]){address}(?![\w@-]|\.\w)"


def _holds(text: str, form: str) -> bool:
    found = re.finditer(form, text, re.IGNORECASE)
    return any(_DENIED.search(text[: match.start()]) is None for match in found)
