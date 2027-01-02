"""What a check watches and when it tells you: the part of a job that makes it one.

A check is a job with no page. It lives in the chat where you set it up, and only
looks and tells. Everything else its job holds is worked out from this record.
"""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal, cast

from lamplighter.ports.job_starts import is_clock_time
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.mailbox import is_mail_account, is_sender

# What a check may tell you between 10 PM and 7 AM: what is due before the end of
# the day that starts then, anything, or nothing.
type NightRule = Literal["due_next_day", "anything", "nothing"]
NIGHT_RULES: tuple[NightRule, ...] = ("due_next_day", "anything", "nothing")

MOST_TOPICS = 4
MOST_WATCHED = 5
MOST_WATCH_WORDS = 80
_MOST_URL_CHARS = 2_000


@dataclass(frozen=True, slots=True)
class Watched:
    """One sender or page, by the words you know it by.

    `at` is an email address or domain, or the page's `https://` address.
    """

    name: str
    at: str


@dataclass(frozen=True, slots=True)
class Topic:
    """One thing worth telling, and the local time you are told it at, as `18:00`.

    None for `tell_at` is right away.
    """

    about: str
    tell_at: str | None = None


@dataclass(frozen=True, slots=True)
class Watch:
    """What a check looks at, what it tells you about, and what it does at night.

    `account` is the account whose new email it reads, and `looks_at` are then the
    senders, none for anyone. Without an account they are pages. No topic at all
    means whatever can't wait.
    """

    account: str | None
    looks_at: tuple[Watched, ...]
    tells: tuple[Topic, ...]
    at_night: NightRule = "due_next_day"

    @property
    def is_wide(self) -> bool:
        """Say whether it reads what anyone sends, so that you are told less often."""
        return self.account is not None and not self.looks_at


def watch_fields(watch: Watch) -> JsonObject:
    """Give what a check watches as the JSON object it is saved as."""
    fields: dict[str, JsonValue] = {
        "looks_at": [{"name": one.name, "at": one.at} for one in watch.looks_at],
        "tells": [_topic_fields(topic) for topic in watch.tells],
        "at_night": watch.at_night,
    }
    if watch.account is not None:
        fields["account"] = watch.account
    return fields


def watch_from_fields(fields: object) -> Watch | str:
    """Give what a check watches back from its fields, or what is wrong with them."""
    if not isinstance(fields, dict):
        return "watch must be an object"
    given = cast(dict[str, Any], fields)
    if not {"looks_at", "tells", "at_night"} <= set(given) <= _FIELDS:
        return "watch must have looks_at, tells and at_night, and may have account"
    account = given.get("account")
    if account is not None and not (
        isinstance(account, str) and is_mail_account(account)
    ):
        return "watch's account must be the id of an email account"
    looks_at = _each(given["looks_at"], MOST_WATCHED, _watched)
    if looks_at is None:
        return f"looks_at must be 0 to {MOST_WATCHED} things, each a name and an at"
    tells = _each(given["tells"], MOST_TOPICS, _topic)
    if tells is None:
        return (
            f"tells must be 0 to {MOST_TOPICS} topics, each an about of 1 to"
            f" {MOST_WATCH_WORDS} characters, and a tell_at as 18:00 or none"
        )
    if given["at_night"] not in NIGHT_RULES:
        return f"at_night must be one of {', '.join(NIGHT_RULES)}"
    watch = Watch(account, looks_at, tells, given["at_night"])
    wrong = _between(watch)
    return watch if wrong is None else wrong


def is_page_address(text: object) -> bool:
    """Say whether a text is a page a check can look at."""
    return (
        isinstance(text, str)
        and re.fullmatch(r"https://[^\s]+", text) is not None
        and len(text) <= _MOST_URL_CHARS
    )


_FIELDS = {"account", "looks_at", "tells", "at_night"}


def _between(watch: Watch) -> str | None:
    if watch.account is None:
        if not watch.looks_at or not watch.tells:
            return "a check of pages must name its pages and what to tell"
        ok, what = is_page_address, "each page must be an https:// address"
    else:
        ok, what = is_sender, "each sender must be an email address or a domain"
        if watch.looks_at and not watch.tells:
            return "a check of some senders must say what to tell"
    if not all(ok(one.at) for one in watch.looks_at):
        return what
    ats = [one.at.casefold() for one in watch.looks_at]
    return None if len(set(ats)) == len(ats) else "looks_at names one thing twice"


def _topic_fields(topic: Topic) -> JsonObject:
    fields: JsonObject = {"about": topic.about}
    return fields if topic.tell_at is None else {**fields, "tell_at": topic.tell_at}


def _each[T](
    value: object, most: int, read: Callable[[Mapping[str, Any]], T | None]
) -> tuple[T, ...] | None:
    if not isinstance(value, list) or len(cast(list[object], value)) > most:
        return None
    found: list[T] = []
    for one in cast(list[object], value):
        item = read(cast(Mapping[str, Any], one)) if isinstance(one, dict) else None
        if item is None:
            return None
        found.append(item)
    return tuple(found)


def _watched(value: Mapping[str, Any]) -> Watched | None:
    if set(value) != {"name", "at"} or not isinstance(value["at"], str):
        return None
    return Watched(value["name"], value["at"]) if _is_words(value["name"]) else None


def _topic(value: Mapping[str, Any]) -> Topic | None:
    if not {"about"} <= set(value) <= {"about", "tell_at"}:
        return None
    at = value.get("tell_at")
    if at is not None and not is_clock_time(at):
        return None
    return Topic(value["about"], at) if _is_words(value["about"]) else None


def _is_words(value: object) -> bool:
    return (
        isinstance(value, str)
        and 1 <= len(value.strip()) <= MOST_WATCH_WORDS
        and value.isprintable()
    )
