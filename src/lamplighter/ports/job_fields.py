"""A job's setup as JSON: how it is written, and the one reader that checks it.

The reader is pure. It checks the form of each field and the rules between
fields, and nothing your settings hold, so a job stays readable when a
repository or a model it names has gone from them. It sits in the ports
because the store, the core and the tool that proposes a job read a job by
the same rules, and an adapter may not import the core.
"""

import hashlib
import json
import math
import re
from collections.abc import Callable, Mapping
from typing import Any, cast

from lamplighter.ports.job_layout import (
    layout_fields,
    layout_from_fields,
    layout_problem,
)
from lamplighter.ports.job_starts import (
    MOST_STARTS,
    WEEKDAYS,
    OnEmail,
    Start,
    cannot_be_so,
    is_date,
    start_fields,
    start_from_fields,
)
from lamplighter.ports.json_text import canonical_json
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_records import PermissionMode, Telling
from lamplighter.ports.scheduled_job import (
    DEFAULT_CATCH_UP_HOURS,
    DEFAULT_WAIT_HOURS,
    ScheduledJob,
    SendLine,
    ToldLine,
    Until,
)
from lamplighter.ports.value_rules import (
    is_artifact_id,
    is_branch_name,
    is_id,
    is_job_id,
    is_skill_name,
    is_time_text,
)
from lamplighter.ports.verdict import CLAIMS, is_check_name
from lamplighter.ports.watch import Watch, watch_fields, watch_from_fields
from lamplighter.ports.zones import is_zone

_MODES: tuple[PermissionMode, ...] = ("auto", "ask", "read_only")
_TELLINGS: tuple[Telling, ...] = ("always", "news_or_problem")

MOST_NAME_CHARS = 60
MOST_BRIEF_CHARS = 4_000
MOST_TOLD_LINES = 50
MOST_UNTIL_CHARS = 200
# The highest limits a job may be given, so a slip of the keyboard is told. The
# most seconds are a week.
_MOST_STEPS = 10_000
_MOST_SECONDS = 604_800
_MOST_DOLLARS = 10_000
# Room for every tool of several accounts of each app.
_MOST_CONNECTOR_TOOLS = 512
# More than the apps there are to connect.
_MOST_APPS = 32
_MICRO = 1_000_000
MOST_WAKE_URLS = 5
MOST_SEND_LINES = 10
# How many times one run may send to one place.
MOST_SENDS = 10
MOST_PLACE_CHARS = 200
MOST_URL_CHARS = 2_000
_WRONG_DOLLARS = f"max_dollars must be a number above 0 and at most {_MOST_DOLLARS:,}"
# A connector tool's model name: a server's name, two underscores, and a
# row's name, at most 64 characters in all, as a mapping file allows.
_CONNECTOR_TOOL = re.compile(r"(?=.{1,64}$)[a-z][a-z0-9]{0,15}__[a-z](?:_?[a-z0-9])*_?")
# When a job is written as paused in the older form with no time: that form
# did not always save one.
_LONG_AGO = "2000-01-01T00:00:00.000Z"


def job_fields(job: ScheduledJob) -> JsonObject:
    """Give a job as the JSON object it is saved as.

    A field that a job may be saved without is left out at its default, so a
    field added later changes the hash of no job saved before it.
    """
    fields: dict[str, JsonValue] = {
        "id": job.id,
        "name": job.name,
        "zone": job.zone,
        "starts": [start_fields(start) for start in job.starts],
        "told": [_told_fields(line) for line in job.told],
        "channel": job.channel,
        "kept_here": job.kept_here,
        "outside": job.outside,
        "catch_up_hours": job.catch_up_hours,
        "wait_hours": job.wait_hours,
        "max_steps": job.max_steps,
        "max_seconds": job.max_seconds,
        "max_micro_dollars": job.max_micro_dollars,
        "check": job.check,
        "wake_test": job.wake_test,
        "wake_on_change": None
        if job.wake_on_change is None
        else list(job.wake_on_change),
    }
    if job.connector_tools:
        fields["connector_tools"] = list(job.connector_tools)
    if job.without:
        fields["without"] = list(job.without)
    if job.permission_mode != "auto":
        fields["permission_mode"] = job.permission_mode
    if job.telling != "always":
        fields["telling"] = job.telling
    if job.sends:
        fields["sends"] = [_send_fields(line) for line in job.sends]
    if job.layout is not None:
        fields["layout"] = layout_fields(job.layout)
    if job.until is not None:
        fields["until"] = _not_none(date=job.until.date, words=job.until.words)
    fields.update(
        _not_none(
            code=job.code,
            base=job.base,
            skill=job.skill,
            from_chat=job.from_chat,
            keeps=job.keeps,
            model=job.model,
            paused_at=job.paused_at,
            paused_until=job.paused_until,
            ended_at=job.ended_at,
            sent_out_at=job.sent_out_at,
            kept_on=job.kept_on,
            watch=None if job.watch is None else watch_fields(job.watch),
        )
    )
    return fields


def job_json(job: ScheduledJob) -> str:
    """Give the job as the one JSON text it is saved as, run from and hashed by."""
    return canonical_json(job_fields(job))


def job_hash(text: str) -> str:
    """Give the SHA-256 of a job's JSON text, as 64 hex characters.

    `kept_here` counts under its first name, `private`. So a job saved before
    the name changed has the same hash as it has now, and no open question or
    undo of it goes stale.
    """
    fields: object = json.loads(text)
    if isinstance(fields, dict) and "kept_here" in fields:
        named = cast(dict[str, JsonValue], fields)
        named["private"] = named.pop("kept_here")
        text = canonical_json(named)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def job_from_json(text: str) -> ScheduledJob:
    """Give the job back from the JSON text `job_json` made.

    A run's row and a question in a chat may be older than this form, and
    hold a job as the jobs file had it. That form is read too. Raises
    ValueError for any other text, which is a bug or a damaged store.
    """
    item: object = json.loads(text)
    if not isinstance(item, dict):
        raise ValueError("a job's JSON is an object")
    fields = cast(dict[str, Any], item)
    job = job_from_fields(_newer_form(fields) if "brief" in fields else fields)
    if isinstance(job, str):
        raise ValueError(job)
    return job


def job_from_fields(fields: Mapping[str, object]) -> ScheduledJob | str:
    """Give the job of these fields, each default filled in, or what is wrong.

    The checks run in a fixed order: each field by itself, then the rules
    between fields. What comes back for a job that breaks one is a sentence
    that names the field. A job saved before `kept_here` had that name calls
    it `private`.
    """
    if "private" in fields and "kept_here" not in fields:
        fields = {
            "kept_here" if key == "private" else key: value
            for key, value in fields.items()
        }
    for key, check in _CHECKS:
        if key in fields:
            wrong = check(fields[key])
            if wrong is not None:
                return cannot_be_so(wrong)
        elif key in _REQUIRED:
            return cannot_be_so(f"{key} is required")
    for key in sorted(fields):
        if key not in _KEYS:
            return cannot_be_so(f"{key} is not a field of a job")
    job = _filled(fields)
    wrong = _between_fields(job)
    return job if wrong is None else cannot_be_so(wrong)


def name_from_id(job_id: str) -> str:
    """Give a job a name made of its id: `morning-notes` is `Morning notes`."""
    words = job_id.replace("-", " ").strip()
    return words[:1].upper() + words[1:]


def micro_dollars(dollars: object) -> int | str:
    """Give a number of dollars in millionths, or what is wrong with it."""
    # A JSON true reads as Python's True, which is an int too.
    is_number = type(dollars) is int or (
        type(dollars) is float and math.isfinite(dollars)
    )
    if is_number:
        micro = math.floor(cast(int | float, dollars) * _MICRO)
        if 1 <= micro <= _MOST_DOLLARS * _MICRO:
            return micro
    return cannot_be_so(_WRONG_DOLLARS)


def _told_fields(line: ToldLine) -> JsonObject:
    return _not_none(text=line.text, chat=line.chat, message=line.message)


def _send_fields(line: SendLine) -> JsonObject:
    return {
        "tool": line.tool,
        "to": line.to,
        "name": line.name,
        "most": line.most,
    }


def _not_none(**values: JsonValue) -> dict[str, JsonValue]:
    return {key: value for key, value in values.items() if value is not None}


def _newer_form(old: Mapping[str, Any]) -> dict[str, Any]:
    # A job of the jobs file held one brief and one start, a flag for whether
    # it was on, and no name.
    fields = {
        key: value
        for key, value in old.items()
        if key not in ("brief", "times", "days", "every_minutes", "once", "enabled")
    }
    fields["name"] = name_from_id(str(old["id"]))
    fields["told"] = [{"text": old["brief"]}]
    if old.get("times") is not None:
        days = old.get("days") or list(WEEKDAYS)
        start = {"kind": "times", "times": old["times"], "days": days}
    elif old.get("every_minutes") is not None:
        start = {"kind": "every", "minutes": old["every_minutes"]}
    else:
        start = {"kind": "once", "at": old.get("once")}
    fields["starts"] = [start]
    # Some fields of that form were written as null for none.
    for key in ("base", "check"):
        if key in fields and fields[key] is None:
            del fields[key]
    if old.get("enabled") is False:
        fields.setdefault("paused_at", _LONG_AGO)
    return fields


def _filled(fields: Mapping[str, object]) -> ScheduledJob:
    # Every value has passed its own check, so each is of its kind.
    values = cast(Mapping[str, Any], fields)
    urls = values.get("wake_on_change")
    until = values.get("until")
    layout = values.get("layout")
    watch = values.get("watch")
    return ScheduledJob(
        id=values["id"],
        name=values["name"].strip(),
        zone=values["zone"],
        starts=tuple(cast(Start, start_from_fields(one)) for one in values["starts"]),
        told=tuple(
            ToldLine(one["text"].strip(), one.get("chat"), one.get("message"))
            for one in values["told"]
        ),
        channel=values.get("channel", "telegram"),
        kept_here=values.get("kept_here", False),
        outside=values.get("outside", False),
        catch_up_hours=values.get("catch_up_hours", DEFAULT_CATCH_UP_HOURS),
        wait_hours=values.get("wait_hours", DEFAULT_WAIT_HOURS),
        max_steps=values.get("max_steps"),
        max_seconds=values.get("max_seconds"),
        max_micro_dollars=values.get("max_micro_dollars"),
        check=values.get("check", CLAIMS),
        wake_test=values.get("wake_test"),
        wake_on_change=None if urls is None else tuple(urls),
        connector_tools=tuple(sorted(values.get("connector_tools", ()))),
        code=values.get("code"),
        base=values.get("base"),
        permission_mode=values.get("permission_mode", "auto"),
        telling=values.get("telling", "always"),
        skill=values.get("skill"),
        from_chat=values.get("from_chat"),
        keeps=values.get("keeps"),
        model=values.get("model"),
        until=None if until is None else Until(until.get("date"), until.get("words")),
        paused_at=values.get("paused_at"),
        paused_until=values.get("paused_until"),
        ended_at=values.get("ended_at"),
        sent_out_at=values.get("sent_out_at"),
        without=tuple(sorted(values.get("without", ()))),
        kept_on=values.get("kept_on"),
        sends=tuple(SendLine(**one) for one in values.get("sends", ())),
        layout=None if layout is None else layout_from_fields(layout),
        watch=None if watch is None else cast(Watch, watch_from_fields(watch)),
    )


def _between_fields(job: ScheduledJob) -> str | None:
    if job.wake_test is not None and job.wake_on_change is not None:
        return "wake_test and wake_on_change cannot both be set"
    if job.base is not None and job.code is None:
        return "base is only allowed with code"
    if job.code is not None and job.check != CLAIMS:
        # A coding job's check is its repository's tests.
        return "a job with code may not have check"
    if job.paused_until is not None and job.paused_at is None:
        return "paused_until is only allowed with paused_at"
    if any(line.tool not in job.connector_tools for line in job.sends):
        return "a job sends only with a tool it may use, so sends names one of those"
    if job.ended_at is not None and job.paused_at is not None:
        return "a job that ended is not paused too"
    return _wrong_mail_starts(job) or _wrong_watch(job)


def _wrong_watch(job: ScheduledJob) -> str | None:
    watch = job.watch
    if watch is None:
        return None
    if job.from_chat is None:
        return "a check lives in a chat, so from_chat is needed with watch"
    if job.code is not None or job.wake_test is not None or job.skill is not None:
        return "a check may not have code, wake_test or skill"
    # What it says it looks at is what it reads, and nothing else starts it.
    ats = tuple(one.at for one in watch.looks_at)
    if watch.account is None:
        same = job.wake_on_change == ats
    else:
        senders = tuple(sorted(at.lower() for at in ats))
        same = job.starts == (OnEmail(watch.account, senders),)
    return None if same else "a check looks at what its watch names, and no more"


def _wrong_mail_starts(job: ScheduledJob) -> str | None:
    accounts = [start.account for start in job.starts if isinstance(start, OnEmail)]
    if not accounts:
        return None
    if len(set(accounts)) != len(accounts):
        return "one account's new email may start it once, with all its senders in one"
    # The run reads the mail with the job's own tools, and has no others.
    its_own = {tool.partition("__")[0] for tool in job.connector_tools}
    if not its_own.issuperset(accounts):
        return "a job that new email starts must use that email's account"
    if job.wake_test is not None or job.wake_on_change is not None:
        # One that found nothing new would use the email up, unread.
        return "a job that new email starts may not have wake_test or wake_on_change"
    return None


type _Check = Callable[[object], str | None]


def _where(ok: Callable[[Any], bool], wrong: str) -> _Check:
    # A check of a value whose one rule is `ok`. A field that may be empty is
    # written with `_or_none`.
    return lambda value: None if ok(value) else wrong


def _or_none(check: _Check) -> _Check:
    return lambda value: None if value is None else check(value)


def _text(ok: Callable[[str], bool]) -> Callable[[object], bool]:
    return lambda value: isinstance(value, str) and ok(value)


def _flag(key: str) -> _Check:
    return _where(lambda value: isinstance(value, bool), f"{key} must be true or false")


def _one_of(key: str, allowed: tuple[str, ...]) -> _Check:
    *first, last = allowed
    # A list or an object has no hash, and `in` a tuple compares instead.
    return _where(
        lambda value: value in allowed, f"{key} must be {', '.join(first)} or {last}"
    )


def _whole(key: str, low: int, high: int) -> _Check:
    # A JSON true reads as Python's True, which is an int too.
    return _where(
        lambda value: type(value) is int and low <= value <= high,
        f"{key} must be a whole number from {low:,} to {high:,}",
    )


def _check_micro_dollars(value: object) -> str | None:
    most = _MOST_DOLLARS * _MICRO
    ok = type(value) is int and 1 <= value <= most
    return None if ok else _WRONG_DOLLARS


def _is_name(text: str) -> bool:
    return 1 <= len(text.strip()) <= MOST_NAME_CHARS and text.isprintable()


def _check_starts(value: object) -> str | None:
    wrong = f"starts must be a list of 1 to {MOST_STARTS} different starts"
    if not isinstance(value, list):
        return wrong
    starts = [start_from_fields(one) for one in cast(list[object], value)]
    problem = next((one for one in starts if isinstance(one, str)), None)
    if problem is not None:
        return problem
    ok = 1 <= len(starts) <= MOST_STARTS and len(set(starts)) == len(starts)
    return None if ok else wrong


def _check_told(value: object) -> str | None:
    wrong = (
        f"what it is told must be 1 to {MOST_TOLD_LINES} lines, each a text and,"
        " when it came from a chat, that chat and the message's number"
    )
    if not isinstance(value, list):
        return wrong
    lines = cast(list[object], value)
    if not 1 <= len(lines) <= MOST_TOLD_LINES or not all(map(_is_told_line, lines)):
        return wrong
    texts = [cast(dict[str, str], line)["text"].strip() for line in lines]
    if not all(texts) or sum(map(len, texts)) > MOST_BRIEF_CHARS:
        return (
            f"what it is told must be 1 to {MOST_BRIEF_CHARS:,} characters, spaces"
            " at both ends not counted"
        )
    return None


def _is_told_line(value: object) -> bool:
    if not isinstance(value, dict):
        return False
    line = cast(dict[str, object], value)
    if not isinstance(line.get("text"), str):
        return False
    if set(line) == {"text"}:
        return True
    chat, message = line.get("chat"), line.get("message")
    return (
        set(line) == {"text", "chat", "message"}
        and isinstance(chat, str)
        and is_id(chat)
        and type(message) is int
        and message >= 1
    )


def _is_sends(value: object) -> bool:
    if not isinstance(value, list):
        return False
    lines = cast(list[object], value)
    if not 1 <= len(lines) <= MOST_SEND_LINES or not all(map(_is_send_line, lines)):
        return False
    places = {(each["tool"], each["to"]) for each in cast(list[dict[str, str]], lines)}
    return len(places) == len(lines)


def _is_send_line(value: object) -> bool:
    if not isinstance(value, dict):
        return False
    line = cast(dict[str, object], value)
    tool, most = line.get("tool"), line.get("most")
    return (
        set(line) == {"tool", "to", "name", "most"}
        and isinstance(tool, str)
        and bool(_CONNECTOR_TOOL.fullmatch(tool))
        and all(is_place(line[key]) for key in ("to", "name"))
        and type(most) is int
        and 1 <= most <= MOST_SENDS
    )


def send_places_schema(description: str) -> JsonObject:
    """Give the schema by which a tool's call names the places a job may send to."""
    text: JsonObject = {
        "type": "string",
        "minLength": 1,
        "maxLength": MOST_PLACE_CHARS,
    }
    return {
        "type": "array",
        "description": description,
        "maxItems": MOST_SEND_LINES,
        "items": {
            "type": "object",
            "properties": {
                "account": {**text, "description": "One of the job's accounts."},
                "to": {
                    **text,
                    "description": "Its id, as looked up, or the email address.",
                },
                "name": {
                    **text,
                    "description": "What the account calls it, or the address again.",
                },
                "most": {
                    "type": "integer",
                    "description": "The most messages in one run. Left out, 1.",
                    "minimum": 1,
                    "maximum": MOST_SENDS,
                },
            },
            "required": ["account", "to", "name"],
            "additionalProperties": False,
        },
    }


def is_place(value: object) -> bool:
    """Say whether a text can be a place to send to, or its name: short and one line."""
    return (
        isinstance(value, str)
        and 1 <= len(value) <= MOST_PLACE_CHARS
        and value == value.strip()
        and value.isprintable()
    )


def _is_until(value: object) -> bool:
    if not isinstance(value, dict):
        return False
    until = cast(dict[str, object], value)
    date, words = until.get("date"), until.get("words")
    return (
        bool(until)
        and set(until) <= {"date", "words"}
        and ("date" not in until or is_date(date))
        and ("words" not in until or _is_until_words(words))
    )


def _check_watch(value: object) -> str | None:
    found = watch_from_fields(value)
    return found if isinstance(found, str) else None


def _is_until_words(value: object) -> bool:
    return (
        isinstance(value, str)
        and 1 <= len(value.strip()) <= MOST_UNTIL_CHARS
        and value.isprintable()
    )


def _is_set_of(most: int, ok: Callable[[str], bool]) -> Callable[[object], bool]:
    # A list of at most so many different texts. They are compared as they
    # print, since a list inside the list has no hash.
    def check(value: object) -> bool:
        if not isinstance(value, list):
            return False
        items = cast(list[object], value)
        return (
            len(items) <= most
            and len(set(map(repr, items))) == len(items)
            and all(isinstance(item, str) and ok(item) for item in items)
        )

    return check


def _is_page(url: str) -> bool:
    return url.startswith("https://") and len(url) <= MOST_URL_CHARS


_is_pages = _is_set_of(MOST_WAKE_URLS, _is_page)
_A_TIME = "must be a time as 2026-12-17T07:30:00.000Z"

_CHECKS: tuple[tuple[str, _Check], ...] = (
    (
        "id",
        _where(
            _text(is_job_id),
            "id must be 1 to 40 characters of a to z, 0 to 9 and -, starting with a"
            " letter",
        ),
    ),
    (
        "name",
        _where(
            _text(_is_name), f"name must be 1 to {MOST_NAME_CHARS} characters on a line"
        ),
    ),
    ("zone", _where(is_zone, "zone must be a time zone name, and not localtime")),
    ("starts", _check_starts),
    ("told", _check_told),
    ("channel", _one_of("channel", ("telegram", "terminal"))),
    ("kept_here", _flag("kept_here")),
    ("outside", _flag("outside")),
    (
        "code",
        _where(_text(bool), "code must be the name of a repository in [[code.repos]]"),
    ),
    ("base", _where(_text(is_branch_name), "base must be a branch name git takes")),
    ("catch_up_hours", _whole("catch_up_hours", 0, 168)),
    ("wait_hours", _whole("wait_hours", 1, 168)),
    ("max_steps", _or_none(_whole("max_steps", 1, _MOST_STEPS))),
    ("max_seconds", _or_none(_whole("max_seconds", 1, _MOST_SECONDS))),
    ("max_micro_dollars", _or_none(_check_micro_dollars)),
    (
        "connector_tools",
        _where(
            _is_set_of(
                _MOST_CONNECTOR_TOOLS,
                lambda name: bool(_CONNECTOR_TOOL.fullmatch(name)),
            ),
            f"connector_tools must be a list of 0 to {_MOST_CONNECTOR_TOOLS} different"
            " connector tool names, each <server>__<tool>",
        ),
    ),
    (
        "check",
        _where(
            _text(is_job_id),
            f"check must be {CLAIMS}, or a check's name by the rule of an id",
        ),
    ),
    (
        "wake_test",
        # Only a script can test for something new: the claims check is no file.
        _or_none(
            _where(
                _text(is_check_name),
                f"wake_test must be a check's name by the rule of an id, not {CLAIMS}",
            )
        ),
    ),
    (
        "wake_on_change",
        _or_none(
            _where(
                lambda value: bool(value) and _is_pages(value),
                f"wake_on_change must be a list of 1 to {MOST_WAKE_URLS} different"
                f" https:// addresses of at most {MOST_URL_CHARS:,} characters",
            )
        ),
    ),
    ("permission_mode", _one_of("permission_mode", _MODES)),
    ("telling", _one_of("telling", _TELLINGS)),
    (
        "skill",
        _where(
            _text(is_skill_name),
            "skill must be a skill's name: 1 to 64 small letters, digits and hyphens",
        ),
    ),
    (
        "from_chat",
        _where(
            _text(is_id), "from_chat must be the id of the chat that set the job up"
        ),
    ),
    ("keeps", _where(_text(is_artifact_id), "keeps must be the id of an artifact")),
    ("model", _where(_text(bool), "model must be the name of a model in the settings")),
    (
        "until",
        _where(
            _is_until,
            "until must be a date YYYY-MM-DD, words of 1 to"
            f" {MOST_UNTIL_CHARS} characters on a line, or both",
        ),
    ),
    (
        "sends",
        _where(
            _is_sends,
            f"sends must be a list of 1 to {MOST_SEND_LINES} different places, each a"
            f" tool, the place, its name, and most from 1 to {MOST_SENDS}",
        ),
    ),
    ("paused_at", _where(_text(is_time_text), f"paused_at {_A_TIME}")),
    ("paused_until", _where(is_date, "paused_until must be a date YYYY-MM-DD")),
    ("ended_at", _where(_text(is_time_text), f"ended_at {_A_TIME}")),
    ("sent_out_at", _where(_text(is_time_text), f"sent_out_at {_A_TIME}")),
    (
        "without",
        _where(
            _is_set_of(_MOST_APPS, is_job_id),
            f"without must be a list of 0 to {_MOST_APPS} different apps",
        ),
    ),
    (
        "kept_on",
        _where(
            _is_until_words,
            f"kept_on must be words of 1 to {MOST_UNTIL_CHARS} characters on a line",
        ),
    ),
    ("layout", layout_problem),
    ("watch", _check_watch),
)
_KEYS = frozenset(key for key, _ in _CHECKS)
_REQUIRED = frozenset({"id", "name", "zone", "starts", "told"})
