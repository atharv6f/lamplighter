"""Takes a model's thinking out of a reply's text, where Google puts it.

Google's chat completions have no field for thinking. They write it at the
start of the text, between `<thought>` and `</thought>`:
https://discuss.ai.google.dev/t/93130
"""

from typing import Literal

_OPENS, _CLOSES = "<thought>", "</thought>"

type Told = tuple[Literal["reasoning", "text"], str]


class ThoughtTags:
    """Splits a text that comes in pieces, whose tags may be cut anywhere.

    Thinking is only looked for where it can stand: before the first word of
    the answer. An answer that writes about the tag keeps it.
    """

    def __init__(self) -> None:
        """Start before the first piece."""
        self._state: Literal["before", "inside", "answer"] = "before"
        self._held = ""

    def split(self, piece: str) -> list[Told]:
        """Give what `piece` completes, and keep back what may be half a tag."""
        self._held += piece
        told: list[Told] = []
        if self._state == "before" and self._held.startswith(_OPENS):
            self._held = self._held.removeprefix(_OPENS)
            self._state = "inside"
        if self._state == "inside":
            told += self._thought()
        if self._state == "before" and not _OPENS.startswith(self._held):
            self._state = "answer"
        if self._state == "answer":
            told += self.rest()
        return told

    def rest(self) -> list[Told]:
        """Give what was kept back, once nothing can follow it."""
        held, self._held = self._held, ""
        kind = "reasoning" if self._state == "inside" else "text"
        return [(kind, held)] if held else []

    def _thought(self) -> list[Told]:
        thought, closed, after = self._held.partition(_CLOSES)
        if closed:
            self._held, self._state = after, "answer"
        else:
            whole = len(thought) - _half_tag_at_end(thought)
            thought, self._held = thought[:whole], thought[whole:]
        return [("reasoning", thought)] if thought else []


def _half_tag_at_end(text: str) -> int:
    """Give how many of the last characters may be the start of the closing tag."""
    longest = min(len(text), len(_CLOSES) - 1)
    for size in range(longest, 0, -1):
        if _CLOSES.startswith(text[-size:]):
            return size
    return 0
