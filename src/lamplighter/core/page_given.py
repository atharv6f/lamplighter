"""Whether a page's address was given to the run, or its own model made it up.

New mail can start a job's run, so whoever wrote it chose that the run happens and
what it reads first. Hidden words in it could ask for a page whose address holds
something the model has read, and fetching that page would hand it over. An address
that stood somewhere before the model wrote it can hold nothing the model put there.
"""

import html
import json
import re
from collections.abc import Iterator, Sequence
from urllib.parse import unquote

from lamplighter.core.accounts import is_connector_name
from lamplighter.core.event_types import (
    MODEL_RESPONSE,
    TOOL_INTENT,
    TOOL_RESULT,
)
from lamplighter.core.policy import WEB_READS
from lamplighter.core.shared_words import shown_words
from lamplighter.core.user_message import is_typed
from lamplighter.ports import (
    USER_MESSAGE,
    Event,
    JsonObject,
    JsonValue,
    read_output_id,
)

# An address ends at a space, a quote, a bracket or a backslash. The marks after it
# belong to the sentence around it.
_ADDRESS = re.compile(r"https?://[^\s<>\"'`\\\[\](){}|^]+", re.IGNORECASE)
# What JSON writes for a line's end, a tab or a quote.
_ESCAPED = re.compile(r'\\[nrtbf"\\]')
_AFTER_IT = ".,;:!?*_"
_READ_OUTPUT = "read_output"


def page_given(url: JsonValue, events: Sequence[Event]) -> bool:
    """Say whether an address stood in what the run was given before its model wrote it.

    Given are what the job was told, what you typed, and what the web and your
    accounts gave. A file or a command's output is not: the run may have put the
    address together there itself.
    """
    if not isinstance(url, str):
        return False
    wanted = _as_asked(url)
    for given, text in _in_order(events):
        if given and wanted in map(_as_asked, _ADDRESS.findall(html.unescape(text))):
            return True
        if not given and _letters(wanted.partition("://")[2]) in _letters(text):
            return False
    return False


def _as_asked(url: str) -> str:
    # What a server is asked for: the part after `#` never leaves this Mac.
    return url.partition("#")[0].rstrip(_AFTER_IT).rstrip("/")


def _letters(text: str) -> str:
    # The model may have written it with other marks between, and had a search or a
    # draft give it back as an address.
    plain = unquote(html.unescape(_ESCAPED.sub("", text)))
    return "".join(filter(str.isalnum, plain.casefold()))


def _in_order(events: Sequence[Event]) -> Iterator[tuple[bool, str]]:
    # Each text of the session with whether it was given to the model or is its own.
    intents: dict[str, JsonObject] = {}
    kept: set[JsonValue] = set()
    for event in events:
        payload = event.payload
        if event.type == USER_MESSAGE:
            if payload.get("job_id") is not None or is_typed(payload):
                yield True, shown_words(payload)
        elif event.type == MODEL_RESPONSE:
            yield False, json.dumps(payload, ensure_ascii=False)
        elif event.type == TOOL_INTENT:
            intents[event.event_id] = payload
        elif event.type == TOOL_RESULT and _from_outside(
            intents.get(event.cause or "", {}), kept
        ):
            whole = payload.get("full_output")
            if isinstance(whole, dict):
                kept.add(whole.get("sha256"))
            yield True, shown_words(payload).replace("\\/", "/")


def _from_outside(intent: JsonObject, kept: set[JsonValue]) -> bool:
    # The rest of a long result is read with a tool of its own.
    name = str(intent.get("name"))
    if name == _READ_OUTPUT:
        more = read_output_id(str(intent.get("target")))
        return more is not None and more[0] in kept
    return is_connector_name(name) or name in WEB_READS
