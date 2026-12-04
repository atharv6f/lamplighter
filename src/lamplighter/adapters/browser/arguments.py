"""The browser's own checks of a call's arguments, and the target each call names.

The core's schema check knows types and lengths. A ref's form, an
address's form, control characters, and the shape of a press's fields are
checked here, and a call that breaks one does nothing. These functions
never raise, whatever the arguments hold, because a provider gives a
mistake back to the model as a result.
"""

import re
from collections.abc import Mapping
from urllib.parse import urlsplit

from lamplighter.adapters.browser.entries import (
    BACK,
    FIND,
    FOLLOW,
    LOOK,
    MOST_FIELDS,
    MOST_NAME_CHARS,
    MOST_PARTS,
    MOST_TYPED_CHARS,
    MOST_URL_CHARS,
    OPEN,
    PRESS,
    TYPE,
)
from lamplighter.adapters.browser.settings import Site
from lamplighter.ports import JsonValue

_REF = re.compile(r"[A-Za-z0-9]{1,16}")
# Every control character but tab, which a form's text may hold.
_CONTROL = re.compile(r"[\x00-\x08\x0a-\x1f\x7f-\x9f]")
_TYPING_KEYS = frozenset({"ref", "field", "text"})
_KEYS = {
    OPEN: frozenset({"url"}),
    FOLLOW: frozenset({"ref"}),
    BACK: frozenset[str](),
    LOOK: frozenset({"part"}),
    FIND: frozenset({"text"}),
    TYPE: _TYPING_KEYS,
    PRESS: frozenset({"ref", "element", "within", "page", "fields"}),
}
_OPTIONAL = {LOOK: frozenset({"part"})}
_FIXED_TARGET = "browser"


def problem(
    name: str, arguments: Mapping[str, JsonValue], *, signed_in: bool
) -> str | None:
    """Give what is wrong with a call's arguments, in words, or None.

    In a signed-in reader a typing also names its page, so its question
    can show where the text goes.
    """
    page = frozenset({"page"} if name == TYPE and signed_in else ())
    keys = _KEYS[name] | page
    given = set(arguments)
    if not given <= keys or not keys - _OPTIONAL.get(name, frozenset()) <= given:
        listed = ", ".join(sorted(keys)) or "no arguments"
        return f"{name} takes exactly {listed}."
    match name:
        case "browser_open":
            return _url_problem(arguments["url"])
        case "browser_follow":
            return _ref_problem(arguments["ref"])
        case "browser_look":
            return _part_problem(arguments.get("part", 1))
        case "browser_find":
            return _text_problem("text", arguments["text"], 1, MOST_NAME_CHARS)
        case "browser_type":
            return _typing_problem(arguments)
        case "browser_press":
            return _press_problem(arguments)
        case _:
            return None


def outside_site(url: str, site: Site) -> str | None:
    """Give why a checked address is not one a site's reader may open, or None.

    It must be `https://` on port 443 at a host of one of the site's origins.
    """
    parts = urlsplit(url)
    hosts = {urlsplit(origin).hostname for origin in site.origins}
    try:
        port = parts.port
    except ValueError:
        port = -1
    if (
        parts.scheme != "https"
        or parts.hostname not in hosts
        or port not in (None, 443)
    ):
        origins = ", ".join(site.origins)
        return f"This reader may open only the addresses of {site.name}: {origins}."
    return None


def target(name: str, arguments: Mapping[str, JsonValue]) -> str:
    """Give the one text that names what a call touches.

    An open names its address, a follow and an open reader's typing the
    ref, and a press and a signed-in typing the page they act on. An
    argument that is missing or not a text gives the fixed target, so this
    never raises.
    """
    match name:
        case "browser_open":
            return _given(arguments, "url", "", _FIXED_TARGET)
        case "browser_follow":
            return _given(arguments, "ref", "browser:", _FIXED_TARGET)
        case "browser_type" if "page" in arguments:
            return _given(arguments, "page", "type:", _FIXED_TARGET)
        case "browser_type":
            return _given(arguments, "ref", "browser:", _FIXED_TARGET)
        case "browser_press":
            return _given(arguments, "page", "press:", _FIXED_TARGET)
        case _:
            return _FIXED_TARGET


def _given(
    arguments: Mapping[str, JsonValue], key: str, prefix: str, fixed: str
) -> str:
    value = arguments.get(key)
    return prefix + value if isinstance(value, str) else fixed


def _url_problem(url: JsonValue) -> str | None:
    if not isinstance(url, str) or not 1 <= len(url) <= MOST_URL_CHARS:
        return f"url must be a text of 1 to {MOST_URL_CHARS} characters."
    if _CONTROL.search(url) is not None or " " in url:
        return "url must hold no space or control character."
    try:
        parts = urlsplit(url)
        parts.port  # noqa: B018 - reading it checks the port's form
    except ValueError:
        return "url is not a web address."
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return "url must start with http:// or https:// and name a host."
    if parts.username is not None or parts.password is not None:
        return "url must hold no user or password."
    return None


def _ref_problem(ref: JsonValue) -> str | None:
    if not isinstance(ref, str) or _REF.fullmatch(ref) is None:
        return "ref must be 1 to 16 letters and digits, as in e12."
    return None


def _part_problem(part: JsonValue) -> str | None:
    if isinstance(part, bool) or not isinstance(part, int):
        return "part must be a whole number."
    if not 1 <= part <= MOST_PARTS:
        return f"part must be from 1 to {MOST_PARTS}."
    return None


def _text_problem(key: str, value: JsonValue, least: int, most: int) -> str | None:
    if not isinstance(value, str) or not least <= len(value) <= most:
        return f"{key} must be a text of {least} to {most} characters."
    if _CONTROL.search(value) is not None:
        return f"{key} must hold no control character but tab."
    return None


def _typing_problem(arguments: Mapping[str, JsonValue]) -> str | None:
    checks = (
        _ref_problem(arguments["ref"]),
        _text_problem("field", arguments["field"], 1, MOST_NAME_CHARS),
        _text_problem("text", arguments["text"], 0, MOST_TYPED_CHARS),
    )
    if "page" in arguments:
        checks += (_text_problem("page", arguments["page"], 1, MOST_URL_CHARS),)
    return next((found for found in checks if found is not None), None)


def _press_problem(arguments: Mapping[str, JsonValue]) -> str | None:
    checks = (
        _ref_problem(arguments["ref"]),
        _text_problem("element", arguments["element"], 1, MOST_NAME_CHARS),
        _text_problem("within", arguments["within"], 0, MOST_NAME_CHARS),
        _text_problem("page", arguments["page"], 1, MOST_URL_CHARS),
        _fields_problem(arguments["fields"]),
    )
    return next((found for found in checks if found is not None), None)


def _fields_problem(fields: JsonValue) -> str | None:
    if not isinstance(fields, list) or len(fields) > MOST_FIELDS:
        return f"fields must be a list of at most {MOST_FIELDS} fields."
    for field in fields:
        if not isinstance(field, dict) or frozenset(field) != _TYPING_KEYS:
            return "each of fields must be an object of exactly ref, field and text."
        found = _typing_problem(field)
        if found is not None:
            return found
    return None
