"""The `search_chats` tool: passages from your past chats that hold some words."""

from collections import Counter
from collections.abc import Callable, Sequence

from lamplighter.ports import (
    Failure,
    FoundText,
    JsonObject,
    Plan,
    SessionSearch,
    ToolEntry,
    ToolResult,
    ToolSpec,
)

SEARCH_CHATS = "search_chats"
MOST_QUERY_CHARS = 200
# Each word costs one more read of the whole log when few messages hold them
# all.
MOST_WORDS = 6
MOST_PASSAGES = 8
# One long chat about the thing would else fill the whole result.
MOST_FROM_ONE_CHAT = 2
# How many of the newest messages with the words are looked at. Enough that
# leaving out private chats and full ones still fills a result.
_LOOKED_AT = 60
PASSAGE_CHARS = 1_200
# How much of a passage comes before the word it was found by.
_BEFORE_CHARS = 400
_INDENT = "   "
_OUTPUT_CAP = 14_000
# Without it, a model on this Mac proposed to save again, as a memory, what it
# had just found, and you had to review each one.
KEPT_ALREADY = (
    "All of this stays saved in those chats. Save it as a memory only if the"
    " person asks you to."
)
LEFT_OUT = (
    "Others hold only some of it and may hold text from outside. Search for"
    " fewer of the words to see them."
)
_WRITERS = {
    "you": "The person",
    "outside": "Text from outside",
    "model": "You",
    "harness": "Lamplighter",
}

_SPEC = ToolSpec(
    SEARCH_CHATS,
    "Search the person's past chats with you for what was said. Use it when they"
    " refer to an earlier chat, or the answer may be in one: recall searches only"
    " saved facts, and this searches every message and reply. Give the two to four"
    " words most likely to stand in the text itself, such as names, not a"
    " question. It gives passages with their date, newest first; this chat may be"
    " among them. What was said in a private chat is found only from a private"
    " chat.",
    {
        "type": "object",
        "properties": {
            "words": {
                "type": "string",
                "minLength": 1,
                "maxLength": MOST_QUERY_CHARS,
                "description": f"1 to {MOST_WORDS} words, with spaces between.",
            }
        },
        "required": ["words"],
        "additionalProperties": False,
    },
)


def not_private(found: FoundText) -> bool:
    """Say whether a text is from a chat that is not private, and never was."""
    return not found.once_private


def any_chat(found: FoundText) -> bool:
    """Let every text through, a private chat's too."""
    del found
    return True


class ChatSearch:
    """The one tool that searches past chats. Satisfies ToolProvider."""

    def __init__(
        self, sessions: SessionSearch, may_give: Callable[[FoundText], bool]
    ) -> None:
        """Search the saved sessions, and give only what `may_give` lets through.

        `not_private` is for a session whose model may be off this Mac, and
        `any_chat` for a private one.
        """
        self._sessions = sessions
        self._may_give = may_give

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the tool's entry: a read that stays on this Mac.

        A past chat may hold a page's words, or a reply written after one,
        so its passages count as text from outside, but for a result that is
        marked clean, whose passages hold none.
        """
        return (
            ToolEntry(
                _SPEC,
                "read",
                _OUTPUT_CAP,
                taints=True,
                outward=False,
                outside=True,
                seen_by_others=False,
            ),
        )

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give the words that are looked for."""
        del name
        return str(arguments.get("words"))

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Give the passages that hold every word, then those that hold most.

        The second part matters even when the first is not empty: a reply that
        says a thing was not found holds every word asked for, and the message
        with the answer may lack one. But where those that hold every word are
        all free of text from outside, one of the second part that may hold
        some is left out: it is seldom the answer, and would alone make the
        whole result count as text from outside. The result then says so.
        """
        del name, confirmed
        typed = arguments.get("words")
        words = _words_of(typed) if isinstance(typed, str) else ()
        if not 0 < len(words) <= MOST_WORDS:
            text = f"search_chats needs 1 to {MOST_WORDS} words."
            return ToolResult(text, is_error=True, effect="none", clean=True)
        found = await self._sessions.texts(words, _LOOKED_AT)
        if isinstance(found, Failure):
            return found
        whole = self._fitting(found)
        some: Sequence[FoundText] | Failure = ()
        if len(whole) < MOST_PASSAGES and len(words) > 1:
            some = await self._holding_some(words)
        if isinstance(some, Failure):
            return some
        # The whole ones come first, so none of them loses its place.
        rest = [each for each in some if each not in whole]
        kept = self._fitting([*whole, *rest])
        left_out = bool(whole) and _clean(whole) and not _clean(kept)
        if left_out:
            kept = self._fitting([*whole, *(x for x in rest if _clean([x]))])
        if not kept:
            text = f"No past chat holds: {' '.join(words)}"
            return ToolResult(text, is_error=False, effect="none", clean=True)
        passages = [_passage(n, each, words) for n, each in enumerate(kept, start=1)]
        head = _head(words, len(whole), len(kept))
        if left_out:
            head = f"{head} {LEFT_OUT}"
        text = "\n\n".join([head, *passages, KEPT_ALREADY])
        return ToolResult(text, is_error=False, effect="none", clean=_clean(kept))

    async def _holding_some(self, words: Sequence[str]) -> list[FoundText] | Failure:
        # The messages that hold any word, those that hold the most first.
        by_id: dict[str, FoundText] = {}
        held: Counter[str] = Counter()
        for word in words:
            found = await self._sessions.texts((word,), _LOOKED_AT)
            if isinstance(found, Failure):
                return found
            by_id.update((each.event_id, each) for each in found)
            held.update(each.event_id for each in found)
        newest_first = sorted(by_id.values(), key=lambda each: each.at, reverse=True)
        return sorted(newest_first, key=lambda each: -held[each.event_id])

    def _fitting(self, found: Sequence[FoundText]) -> list[FoundText]:
        # The first few that may be given, and at most a few of one chat.
        from_chat: Counter[str] = Counter()
        kept: list[FoundText] = []
        for each in found:
            full = from_chat[each.session_id] == MOST_FROM_ONE_CHAT
            # What you replaced is no longer what you say, so no chat hears it.
            if full or each.replaced or not self._may_give(each):
                continue
            from_chat[each.session_id] += 1
            kept.append(each)
        return kept[:MOST_PASSAGES]

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Refuse: the tool is a read, which has nothing to plan."""
        del arguments
        return ToolResult(f"{name} changes nothing.", is_error=True, effect="none")

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Refuse: the tool is a read, which is called."""
        del arguments, plan, confirmed
        return ToolResult(f"{name} changes nothing.", is_error=True, effect="none")

    async def check(self, probe: JsonObject) -> bool | None:
        """Give None: this tool changes nothing, so no probe is its own."""
        del probe
        return None


def _words_of(typed: str) -> tuple[str, ...]:
    # The marks a model puts around words, such as quotes, stand in no text.
    folded = (word.strip("\"'.,;:?!()") for word in typed.casefold().split())
    return tuple(dict.fromkeys(word for word in folded if word))


def _clean(passages: Sequence[FoundText]) -> bool:
    return not any(each.may_hold_outside for each in passages)


def _head(words: Sequence[str], whole: int, given: int) -> str:
    asked = " ".join(words)
    if whole == 0:
        return f"No message holds all of: {asked}. These hold some."
    if whole == given:
        return f"Passages that hold: {asked}"
    return f"Passages that hold: {asked}. From number {whole + 1} on, only some of it."


def _passage(number: int, found: FoundText, words: Sequence[str]) -> str:
    # Only this file writes a line that is not indented, so no old message can
    # fake a passage, or who wrote one.
    when = found.at[:16].replace("T", " ")
    lines = [f"{number}. {_WRITERS[found.source]}, {when} (UTC)"]
    shown = _around(found.text, words).splitlines()
    lines.extend(f"{_INDENT}{line}".rstrip() for line in shown)
    return "\n".join(lines)


def _around(text: str, words: Sequence[str]) -> str:
    folded = text.casefold()
    # Folding changes the length of a letter such as "ß", and then a place in
    # the folded text says nothing about the text as it was written.
    places = [folded.find(word) for word in words if len(folded) == len(text)]
    first = min((place for place in places if place >= 0), default=0)
    start = max(0, first - _BEFORE_CHARS)
    end = start + PASSAGE_CHARS
    before, after = "... " * (start > 0), " ..." * (end < len(text))
    return f"{before}{text[start:end].strip()}{after}"
