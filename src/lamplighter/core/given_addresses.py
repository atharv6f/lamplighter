"""The addresses a run may hand to you: only those you typed or the web gave. Pure.

A mail or a file that says "pay here" must not get a button. Nor may it by a
detour: a model that searches for such an address, or fetches it, gets a
result that repeats it. So the words a call was sent are never taken for an
answer, and a page counts only when its own address was one that was given.
"""

import re
from collections.abc import Sequence
from urllib.parse import urlsplit

from lamplighter.core import event_types
from lamplighter.core.shared_words import shown_words
from lamplighter.core.user_message import is_typed
from lamplighter.ports import Event, JsonObject, JsonValue, read_output_id

SEARCH_THE_WEB = "web_search"
FETCH_THE_WEB = "web_fetch"
# What may not follow an address: more of it, or the mark of one cut short.
_ENDS = r"/?(?![\w@?#%&=+~/…-]|\.[\w.]|:\d)"


def is_given(address: str, texts: Sequence[str]) -> bool:
    """Say whether one of the texts holds this https address, whole.

    You may type an address without its `https://`. One with no page and no
    `www.` may then be the name of a file, as `notes.md` is, so it counts
    only with it.
    """
    try:
        parts = urlsplit(address)
    except ValueError:
        return False
    # Anything before an `@` is a sign-in, which also hides the real site.
    if parts.scheme != "https" or "@" in parts.netloc or not parts.hostname:
        return False
    if not address.isprintable() or " " in address:
        return False
    bare = address.removeprefix("https://").removesuffix("/")
    is_site = "/" in bare or bare.startswith("www.")
    needed = re.escape(bare if is_site else f"https://{bare}")
    # Not the end of a longer name, nor the start of one.
    whole = re.compile(rf"(?<![\w.@-]){needed}{_ENDS}")
    return any(whole.search(text) for text in texts)


def texts_that_give(
    events: Sequence[Event], named: Sequence[str] = ()
) -> tuple[str, ...]:
    """Give the texts of a session that an address may be handed over from.

    `named` are addresses that you gave outside it, as the pages of a check.
    """
    given = _Given(named)
    for event in events:
        given.read(event)
    return tuple(given.texts)


class _Given:
    """What you typed, and what the web gave for an address or a search."""

    def __init__(self, named: Sequence[str]) -> None:
        self.texts: list[str] = list(named)
        self._intents: dict[str, JsonObject] = {}
        # The hash of each such result that was cut and saved whole.
        self._outputs: set[JsonValue] = set()

    def read(self, event: Event) -> None:
        payload = event.payload
        if event.type == event_types.USER_MESSAGE:
            # A repair's first message quotes the reply it repairs.
            if is_typed(payload) and payload.get("repair") is None:
                self.texts.append(shown_words(payload))
        elif event.type == event_types.TOOL_INTENT:
            self._intents[event.event_id] = payload
        elif event.type == event_types.TOOL_RESULT:
            self._read_result(self._intents.get(event.cause or "", {}), payload)

    def _read_result(self, intent: JsonObject, payload: JsonObject) -> None:
        if payload.get("is_error") is not False:
            return
        text = self._given_by(intent, shown_words(payload))
        if text is None:
            return
        self.texts.append(text)
        whole = payload.get("full_output")
        # A long search saved whole repeats its query, so only a page counts.
        if isinstance(whole, dict) and intent.get("name") == FETCH_THE_WEB:
            self._outputs.add(whole.get("sha256"))

    def _given_by(self, intent: JsonObject, text: str) -> str | None:
        target = str(intent.get("target"))
        match intent.get("name"):
            case name if name == SEARCH_THE_WEB:
                # Its first line repeats the query.
                return text.partition("\n")[2]
            case name if name == FETCH_THE_WEB and is_given(target, self.texts):
                # Its first lines repeat the address.
                return text.partition("\n\n")[2]
            case "read_output":
                named = read_output_id(target)
                known = named is not None and named[0] in self._outputs
                # The page of it may end inside an address, which is then no address.
                return f"{text}…" if known else None
            case _:
                return None
