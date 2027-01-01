"""One row of the table of settings: what a chat may read and change, and how."""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass

from lamplighter.app.own_pages.page import Asking, Builder
from lamplighter.ports import Failure
from lamplighter.ports.owner_link import Refusal

type ValueNow = Callable[[Asking], Awaitable[str | Refusal | Failure]]

NONE = "none"
# The key of the one line of a setting that may be anything, which holds `{to}`.
ANY = ""
CANT_BE = "{name} can't be {to}. It can be: {can_be}."


@dataclass(frozen=True, slots=True)
class Setting:
    """A setting. What has no row can't be changed from a chat.

    `about` says what it does, and `can_be` what it may be set to, both for the
    model. `page` is the page of Settings it is on. `change` takes the setting's own
    name first. `lines` say what is so with each value, as you are shown it.
    """

    page: str
    about: str
    can_be: str
    now: ValueNow
    change: Builder
    lines: Mapping[str, str]


def cant_be(name: str, to: str | None, can_be: str) -> str:
    """Say that a setting can't be that, and what it can be."""
    return CANT_BE.format(name=name, to=to, can_be=can_be)


def one_of(to: str | None, values: Mapping[str, object]) -> str | None:
    """Give the value the model means, however it wrote its capitals, or None."""
    said = (to or "").strip().casefold()
    return next((value for value in values if value.casefold() == said), None)
