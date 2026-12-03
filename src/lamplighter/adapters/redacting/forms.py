"""The forms of the secrets in use, and the scrub of a text, a JSON value and bytes."""

import base64
import json
import logging
import sys
import traceback
import urllib.parse
from collections.abc import Callable, Mapping, Sequence
from types import TracebackType

from lamplighter.ports import Failure, JsonObject, JsonValue, Secret

_SOURCE = "redacting"
# A base64 character holds six bits. When the value starts one or two bytes
# into a group of three, the first 8 or 16 bits of the group come from the
# bytes before it, so the first two or three characters hold some of them.
_LEAD = (0, 2, 3)
# When the value ends inside a group, the last character holds bits of the
# byte after it.
_TAIL = 1
_SHORTEST_CUT = 16

type OnHit = Callable[[str, str], None]


class _Form:
    __slots__ = ("name", "text", "data", "placeholder")

    def __init__(self, name: str, text: str) -> None:
        self.name = name
        self.text = text
        self.data = text.encode()
        self.placeholder = f"<secret {name}>"


class Redaction:
    """The forms of the secrets in use, and what to do with a hit.

    `on_hit(store, name)` is called once for each form found in each value
    given to `text`, `json` or `data`. `has_hit` only says.
    """

    __slots__ = ("_forms", "_on_hit")

    def __init__(self, secrets: Sequence[Secret], on_hit: OnHit) -> None:
        """Work out every form of each secret, longest first."""
        self._forms: tuple[_Form, ...] = ()
        self._on_hit = on_hit
        for secret in secrets:
            self.add(secret)

    def add(self, secret: Secret) -> None:
        """Scan for `secret` too, from now on. A form already known keeps its name.

        The broker calls this for each secret it reads or gets after the
        start, so a token is scanned for the moment the harness holds it.
        """
        forms = {form.text: form for form in self._forms}
        for text in _forms_of(secret.reveal()):
            forms.setdefault(text, _Form(secret.name, text))
        # Longest first, so a secret that holds another is replaced whole.
        ordered = sorted(forms.values(), key=lambda form: (-len(form.text), form.text))
        self._forms = tuple(ordered)

    def __repr__(self) -> str:
        names = sorted({form.name for form in self._forms})
        return f"Redaction({', '.join(names)})"

    def text(self, store: str, value: str) -> str:
        """Give `value` with each form replaced. A clean value comes back as it is."""
        found: set[int] = set()
        scrubbed = self._scrub(value, found)
        self._report(store, found)
        return scrubbed

    def json(self, store: str, value: JsonObject) -> JsonObject | Failure:
        """Give `value` with each form replaced in every text, keys included.

        A clean value comes back as it is. Two keys of one object that become
        the same are `invalid_input`.
        """
        found: set[int] = set()
        scrubbed = self._object(value, found)
        if not isinstance(scrubbed, Failure):
            self._report(store, found)
        return scrubbed

    def data(self, store: str, value: bytes) -> bytes:
        """Give `value` with each form's UTF-8 bytes replaced."""
        found: set[int] = set()
        for index, form in enumerate(self._forms):
            if form.data in value:
                value = value.replace(form.data, form.placeholder.encode())
                found.add(index)
        self._report(store, found)
        return value

    def has_hit(self, value: bytes) -> bool:
        """Say whether any form's UTF-8 bytes are in `value`."""
        return any(form.data in value for form in self._forms)

    def _scrub(self, value: str, found: set[int]) -> str:
        for index, form in enumerate(self._forms):
            if form.text in value:
                value = value.replace(form.text, form.placeholder)
                found.add(index)
        return value

    def _scrub_value(self, value: JsonValue, found: set[int]) -> JsonValue | Failure:
        if isinstance(value, str):
            return self._scrub(value, found)
        if isinstance(value, Mapping):
            return self._object(value, found)
        if isinstance(value, Sequence):
            return self._array(value, found)
        return value

    def _array(
        self, value: Sequence[JsonValue], found: set[int]
    ) -> JsonValue | Failure:
        items: list[JsonValue] = []
        for item in value:
            scrubbed = self._scrub_value(item, found)
            if isinstance(scrubbed, Failure):
                return scrubbed
            items.append(scrubbed)
        if all(new is old for new, old in zip(items, value, strict=True)):
            return value
        return items

    def _object(self, value: JsonObject, found: set[int]) -> JsonObject | Failure:
        fields: dict[str, JsonValue] = {}
        same = True
        for key, item in value.items():
            new_key = self._scrub(key, found)
            scrubbed = self._scrub_value(item, found)
            if isinstance(scrubbed, Failure):
                return scrubbed
            if new_key in fields:
                return Failure(
                    kind="invalid_input",
                    effect="none",
                    message=(
                        "Two keys of one object are the same once a secret's value"
                        " is taken out of them."
                    ),
                    source=_SOURCE,
                )
            fields[new_key] = scrubbed
            same = same and new_key is key and scrubbed is item
        return value if same else fields

    def _report(self, store: str, found: set[int]) -> None:
        for index in sorted(found):
            self._on_hit(store, self._forms[index].name)


class ScrubbingFormatter(logging.Formatter):
    """Formats a record as `inner` does, traceback and stack included, then scrubs it.

    It never drops a record. A filter would not do: Python runs a logger's
    filters only for records made on that logger, and the traceback's text
    is made later, by the formatter.
    """

    def __init__(
        self, inner: logging.Formatter, redaction: Redaction, store: str
    ) -> None:
        """Format with `inner`, then scrub with `redaction`, naming `store` on a hit."""
        super().__init__()
        self._inner = inner
        self._redaction = redaction
        self._store = store

    def format(self, record: logging.LogRecord) -> str:
        """Give the scrubbed line of `record`."""
        return self._redaction.text(self._store, self._inner.format(record))


def scrubbing_excepthook(
    redaction: Redaction, store: str
) -> Callable[[type[BaseException], BaseException, TracebackType | None], None]:
    """Give an `excepthook` that prints the traceback scrubbed, to standard error."""

    def hook(
        kind: type[BaseException], error: BaseException, trace: TracebackType | None
    ) -> None:
        text = "".join(traceback.format_exception(kind, error, trace))
        sys.stderr.write(redaction.text(store, text))
        sys.stderr.flush()

    return hook


def _forms_of(value: str) -> tuple[str, ...]:
    # A bot's token is a number, a colon and its secret part, and a ping URL
    # ends in its secret part. The part after the last ":" or "/" is a
    # secret of its own, as long as it is not too short to find by chance.
    tails = {value.rpartition(mark)[2] for mark in (":", "/")}
    secret_parts = {value} | {tail for tail in tails if len(tail) >= _SHORTEST_CUT}
    return tuple({form for part in secret_parts for form in _encodings_of(part)})


def _encodings_of(value: str) -> set[str]:
    raw = value.encode()
    forms = {
        value,
        json.dumps(value)[1:-1],
        urllib.parse.quote(value, safe=""),
        raw.hex(),
        raw.hex().upper(),
    }
    for shift, lead in enumerate(_LEAD):
        encoded = base64.b64encode(b"\0" * shift + raw).decode().rstrip("=")
        cut = encoded[lead : len(encoded) - _TAIL]
        if len(cut) >= _SHORTEST_CUT:
            forms.add(cut)
    forms.discard("")
    return forms
