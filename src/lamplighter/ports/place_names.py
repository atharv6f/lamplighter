"""The place names port: what a channel or a person is called, by its id."""

from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.json_value import JsonObject


@dataclass(frozen=True, slots=True)
class PlaceNamed:
    """The one place a call would send to: its id in the call, and its name.

    `name` is None when it could not be read. People off this Mac choose these
    names, so it is outside text.
    """

    id: str
    name: str | None


class PlaceNames(Protocol):
    """Tells where a call goes, for the question you are asked about it.

    Callers can rely on this:

    - The name comes from the service the call would reach, asked at each call,
      and never from what a model wrote.
    - It changes nothing there, and waits a few seconds at most for its answer,
      after the sign-in is renewed where it ran out.
    - A name that can't be read, for whatever reason, is a PlaceNamed with no
      name, so the question can say so. Nothing is raised for it.
    - None is for a call that names no such place, such as an email's, whose
      address you can read.
    """

    async def name_of(self, tool: str, arguments: JsonObject) -> PlaceNamed | None:
        """Give the place this call of `tool` goes to, or None when it has none."""
        ...
