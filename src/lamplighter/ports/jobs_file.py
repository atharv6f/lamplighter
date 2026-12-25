"""The jobs file: its records, and the one reader that checks it whole.

The reader is pure: it takes the file's bytes and the run settings' limits
and gives the jobs in force, or the first problem found. It sits in the
ports because the service and the tool that proposes a job read the file by
the same rules, and an adapter may not import the core.
"""

import dataclasses
import functools
import hashlib
import json
import math
import re
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, cast
from zoneinfo import available_timezones

from lamplighter.ports.failure import Failure
from lamplighter.ports.json_text import canonical_json
from lamplighter.ports.owner_records import PermissionMode, Telling
from lamplighter.ports.value_rules import (
    is_branch_name,
    is_id,
    is_job_id,
    is_skill_name,
    is_time_text,
)
from lamplighter.ports.verdict import CLAIMS, is_check_name

type Weekday = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
type DeliverTo = Literal["telegram", "terminal"]

# The places a job's `channel` may name. `mac` is read as `terminal` and
# `phone` as `telegram`, the names the run ledger and the sender keep.
_CHANNELS: Mapping[str, DeliverTo] = {
    "terminal": "terminal",
    "telegram": "telegram",
    "mac": "terminal",
    "phone": "telegram",
}
_MODES: tuple[PermissionMode, ...] = ("auto", "ask", "read_only")
_TELLINGS: tuple[Telling, ...] = ("always", "news_or_problem")

WEEKDAYS: tuple[Weekday, ...] = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
MOST_BRIEF_CHARS = 4_000
# How long a job's question waits when its table does not say: three days, so
# one asked on a Friday can still be answered on Monday.
DEFAULT_WAIT_HOURS = 72
_SOURCE = "jobs_file"
_TIME = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")
# The years 2000 to 2999. A year at either end of what Python's dates hold
# would put the instant outside them in some zones, and a tick would raise.
_ONCE = re.compile(r"2[0-9]{3}-[0-9]{2}-[0-9]{2} ([01][0-9]|2[0-3]):[0-5][0-9]")
_LINE = re.compile(r"at line (\d+)")
_FORMS = ("times", "every_minutes", "once")
MOST_WAKE_URLS = 5
MOST_URL_CHARS = 2_000
# A connector tool's model name: a server's name, two underscores, and a
# row's name, at most 64 characters in all, as a mapping file allows.
_CONNECTOR_TOOL = re.compile(r"(?=.{1,64}$)[a-z][a-z0-9]{0,15}__[a-z](?:_?[a-z0-9])*_?")


@dataclass(frozen=True, slots=True)
class CodingJobLimits:
    """What a coding job may name, and the limits its own budgets may not pass.

    `repos` are the names of `[[code.repos]]`. The limits are `[code]`'s,
    which take the place of the run settings' for a job with `code`.
    """

    repos: tuple[str, ...]
    max_steps: int
    max_seconds: int
    max_micro_dollars: int


@dataclass(frozen=True, slots=True)
class JobLimits:
    """The run settings' limits, which a job's own budgets may not pass.

    `coding` is None when the settings have no `[code]`, and then no job
    may name a repository.
    """

    max_steps: int
    max_seconds: int
    max_micro_dollars: int
    coding: CodingJobLimits | None = None


@dataclass(frozen=True, slots=True)
class ScheduledJob:
    """One job of the jobs file, with every default filled in.

    Exactly one of `times`, `every_minutes` and `once` is set. `times` is
    sorted, and `days`, set only with `times`, is in the order of the week.
    `once` is a local time in the file's zone, as `YYYY-MM-DD HH:MM`. The
    three budgets are the job's own where it set them, else the run
    settings'. `check` is `claims` or the name of a check in the checks
    folder. At most one of `wake_test`, a check's name, and
    `wake_on_change`, the pages whose change wakes it, is set.
    `connector_tools` are the model names of the connector tools its runs
    may call, sorted. `code` is the repository of `[[code.repos]]` a coding
    job works in, and `base` the branch its copy starts from, None for the
    repository's default branch. Both are None for a job that does not code.
    `permission_mode` is the mode each of its sessions starts in.
    `telling` says whether a run that passed with nothing to look at again
    is still pushed to you.
    `skill` is the name of the skill its runs work by, or None.
    `from_chat` is the session of the chat that set it up, or None for one
    you wrote yourself. That chat may be deleted since.
    `paused_at` is when a paused job was paused, in the saved time form, or
    None: for a job that is on, or one paused by hand with no time written.
    """

    id: str
    times: tuple[str, ...] | None
    days: tuple[Weekday, ...] | None
    every_minutes: int | None
    once: str | None
    brief: str
    channel: DeliverTo
    private: bool
    outside: bool
    catch_up_hours: int
    wait_hours: int
    max_steps: int
    max_seconds: int
    max_micro_dollars: int
    enabled: bool
    check: str
    wake_test: str | None
    wake_on_change: tuple[str, ...] | None
    connector_tools: tuple[str, ...] = ()
    code: str | None = None
    base: str | None = None
    permission_mode: PermissionMode = "auto"
    telling: Telling = "always"
    skill: str | None = None
    from_chat: str | None = None
    paused_at: str | None = None


# The keys a job's JSON text gained with checks. A text written before
# them, as a row of the run ledger may hold, reads with their defaults.
_CHECK_DEFAULTS: dict[str, Any] = {
    "check": CLAIMS,
    "wake_test": None,
    "wake_on_change": None,
}
# The keys `job_json` leaves out of a job that has none of them, or has
# their default.
_LEFT_OUT_WHEN_EMPTY = frozenset(
    {
        "connector_tools",
        "code",
        "base",
        "permission_mode",
        "telling",
        "skill",
        "from_chat",
        "paused_at",
    }
)
# The keys of a job's JSON text: its fields, and the zone of its times.
_JSON_KEYS = frozenset(field.name for field in dataclasses.fields(ScheduledJob)) | {
    "zone"
}


@dataclass(frozen=True, slots=True)
class JobsFile:
    """The jobs in force: the file's zone, its jobs in file order, and its hash.

    `hash` is the SHA-256 of the file's bytes, as 64 hex characters.
    """

    zone: str
    jobs: tuple[ScheduledJob, ...]
    hash: str


def file_hash(data: bytes) -> str:
    """Give the SHA-256 of a jobs file's bytes, as 64 hex characters."""
    return hashlib.sha256(data).hexdigest()


def job_json(job: ScheduledJob, zone: str) -> str:
    """Give the job as the one JSON text its runs are built from and hashed by.

    Every field is present, with each default filled in, and the zone the
    job's times are read in, so a row of the run ledger holds the whole job
    as it was when it was written. `connector_tools` is left out when there
    are none, `code` and `base` when the job does not code, and
    `permission_mode` and `telling` at their defaults, and `skill`,
    `from_chat` and `paused_at` when they are None, so such a job has the
    text and hash it had before jobs could name them.
    """
    fields: dict[str, object] = {
        "id": job.id,
        "times": None if job.times is None else list(job.times),
        "days": None if job.days is None else list(job.days),
        "every_minutes": job.every_minutes,
        "once": job.once,
        "brief": job.brief,
        "channel": job.channel,
        "private": job.private,
        "outside": job.outside,
        "catch_up_hours": job.catch_up_hours,
        "wait_hours": job.wait_hours,
        "max_steps": job.max_steps,
        "max_seconds": job.max_seconds,
        "max_micro_dollars": job.max_micro_dollars,
        "enabled": job.enabled,
        "check": job.check,
        "wake_test": job.wake_test,
        "wake_on_change": None
        if job.wake_on_change is None
        else list(job.wake_on_change),
        "zone": zone,
    }
    if job.connector_tools:
        fields["connector_tools"] = list(job.connector_tools)
    if job.code is not None:
        fields["code"] = job.code
        fields["base"] = job.base
    if job.permission_mode != "auto":
        fields["permission_mode"] = job.permission_mode
    if job.telling != "always":
        fields["telling"] = job.telling
    if job.skill is not None:
        fields["skill"] = job.skill
    if job.from_chat is not None:
        fields["from_chat"] = job.from_chat
    if job.paused_at is not None:
        fields["paused_at"] = job.paused_at
    return canonical_json(fields)


def job_from_json(text: str) -> tuple[ScheduledJob, str]:
    """Give the job and its zone back from the JSON text `job_json` made.

    Raises ValueError for a text `job_json` did not make, which is a bug,
    since only a row of the run ledger holds one.
    """
    item: object = json.loads(text)
    if not isinstance(item, dict):
        raise ValueError("a job's JSON is an object")
    fields = {**_CHECK_DEFAULTS, **cast(dict[str, Any], item)}
    if frozenset(fields) | _LEFT_OUT_WHEN_EMPTY != _JSON_KEYS:
        raise ValueError("a job's JSON has every field of the job and its zone")
    zone = fields.pop("zone")
    for key in ("times", "days", "wake_on_change"):
        if fields[key] is not None:
            fields[key] = tuple(fields[key])
    fields["connector_tools"] = tuple(fields.get("connector_tools", ()))
    return ScheduledJob(**fields), zone


def job_hash(text: str) -> str:
    """Give the SHA-256 of a job's JSON text, as 64 hex characters."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_jobs_file(data: bytes, limits: JobLimits) -> JobsFile | Failure:
    """Read and check the whole file, or give its first problem as one line.

    The checks run in a fixed order: the TOML itself, the top level, each
    job in file order with its fields in a fixed order, the rules between
    fields, then that ids are unique. The Failure's message is the line
    `jobs.toml: <where>: <what>.`, and its kind is `invalid_input`.
    """
    try:
        table = tomllib.loads(data.decode("utf-8"))
    except UnicodeDecodeError:
        return _problem("top level", "the file is not UTF-8")
    except tomllib.TOMLDecodeError as error:
        found = _LINE.search(str(error))
        line = found.group(1) if found else str(data.count(b"\n") + 1)
        return _whole_line(f"jobs.toml: not valid TOML near line {line}.")
    top = _top_level(table)
    if isinstance(top, Failure):
        return top
    zone, items = top
    jobs: list[ScheduledJob] = []
    for number, item in enumerate(items, start=1):
        job = _job(item, number, limits)
        if isinstance(job, Failure):
            return job
        jobs.append(job)
    seen: set[str] = set()
    for job in jobs:
        if job.id in seen:
            return _problem(f'job "{job.id}"', "id is used by another job")
        seen.add(job.id)
    return JobsFile(zone=zone, jobs=tuple(jobs), hash=file_hash(data))


def is_zone(value: object) -> bool:
    """Say whether a value is a time zone's name, spelled as the zone database has it.

    `localtime` is never a zone's name: it is whatever the Mac is set to.
    Nor is a name the database keeps apart from its zones, such as one
    under `posix/` or `right/`, though `zoneinfo` can open its file.
    """
    if not isinstance(value, str) or value == "localtime":
        return False
    # The names are read from the database's folders, and not checked by
    # opening the zone's file: a Mac's disk ignores case, so the file of
    # "pacific/chatham" opens there, and a name saved so fails on a disk
    # that keeps case apart.
    return value in zone_names()


@functools.cache
def zone_names() -> frozenset[str]:
    """Give every zone's name in the zone database, read once for the process.

    Listing the database opens each of its files, which takes tens of
    milliseconds on a Mac, and the status reads your zone at every call.
    The database changes only with a macOS or Python update, which needs
    a restart anyway.
    """
    return frozenset(available_timezones())


def _top_level(
    table: Mapping[str, object],
) -> tuple[str, list[Mapping[str, object]]] | Failure:
    where = "top level"
    if table.get("v") != 1 or type(table.get("v")) is not int:
        return _problem(where, "v must be 1")
    zone = table.get("zone")
    if not is_zone(zone):
        return _problem(where, "zone must be a time zone name, and not localtime")
    items = table.get("jobs", [])
    if not isinstance(items, list) or not all(
        isinstance(item, dict) for item in cast(list[object], items)
    ):
        return _problem(where, "jobs must be a list of tables")
    for key in sorted(table):
        if key not in ("v", "zone", "jobs"):
            return _problem(where, f"{key} is not a key of the jobs file")
    return cast(str, zone), cast(list[Mapping[str, object]], items)


type _Check = Callable[[object, JobLimits], str | None]


def _job(
    item: Mapping[str, object], number: int, limits: JobLimits
) -> ScheduledJob | Failure:
    raw_id = item.get("id")
    valid_id = isinstance(raw_id, str) and is_job_id(raw_id)
    where = f'job "{raw_id}"' if valid_id else f"job {number}"
    limits = _bounds_of(item, limits)
    for key, check in _CHECKS:
        if key in item:
            wrong = check(item[key], limits)
            if wrong is not None:
                return _problem(where, wrong)
        elif key in _REQUIRED:
            return _problem(where, f"{key} is required")
    for key in sorted(item):
        if key not in _KEYS:
            return _problem(where, f"{key} is not a key of a job")
    wrong = _between_fields(item)
    if wrong is not None:
        return _problem(where, wrong)
    return _filled(item, limits)


def _bounds_of(item: Mapping[str, object], limits: JobLimits) -> JobLimits:
    # A coding job's budgets are bounded by `[code]`'s limits, which take
    # the place of the run settings' in its runs.
    coding = limits.coding
    if "code" not in item or coding is None:
        return limits
    return JobLimits(
        coding.max_steps, coding.max_seconds, coding.max_micro_dollars, coding
    )


def _between_fields(item: Mapping[str, object]) -> str | None:
    if sum(form in item for form in _FORMS) != 1:
        return "exactly one of times, every_minutes and once must be set"
    if "days" in item and "times" not in item:
        return "days is only allowed with times"
    if item.get("private") is True and item.get("channel") not in ("mac", "terminal"):
        return 'private = true needs channel = "mac" or "terminal"'
    if "wake_test" in item and "wake_on_change" in item:
        return "wake_test and wake_on_change cannot both be set"
    if "base" in item and "code" not in item:
        return "base is only allowed with code"
    if "paused_at" in item and item.get("enabled") is not False:
        return "paused_at is only allowed with enabled = false"
    if "code" in item and "check" in item:
        # A coding job's check is its repository's tests.
        return "a job with code may not have check"
    return None


def _filled(item: Mapping[str, object], limits: JobLimits) -> ScheduledJob:
    times = item.get("times")
    days = item.get("days")
    has_times = isinstance(times, list)
    dollars = item.get("max_dollars")
    return ScheduledJob(
        id=cast(str, item["id"]),
        times=tuple(sorted(cast(list[str], times))) if has_times else None,
        days=_in_week_order(cast(list[str] | None, days)) if has_times else None,
        every_minutes=cast(int | None, item.get("every_minutes")),
        once=cast(str | None, item.get("once")),
        brief=cast(str, item["brief"]).strip(),
        channel=_CHANNELS[cast(str, item.get("channel", "telegram"))],
        private=cast(bool, item.get("private", False)),
        outside=cast(bool, item.get("outside", False)),
        catch_up_hours=cast(int, item.get("catch_up_hours", 12)),
        wait_hours=cast(int, item.get("wait_hours", DEFAULT_WAIT_HOURS)),
        max_steps=cast(int, item.get("max_steps", limits.max_steps)),
        max_seconds=cast(int, item.get("max_seconds", limits.max_seconds)),
        max_micro_dollars=limits.max_micro_dollars
        if dollars is None
        else _micro(cast(int | float, dollars)),
        enabled=cast(bool, item.get("enabled", True)),
        connector_tools=tuple(sorted(cast(list[str], item.get("connector_tools", [])))),
        check=cast(str, item.get("check", CLAIMS)),
        wake_test=cast(str | None, item.get("wake_test")),
        wake_on_change=_urls(item.get("wake_on_change")),
        code=cast(str | None, item.get("code")),
        base=cast(str | None, item.get("base")),
        permission_mode=cast(PermissionMode, item.get("permission_mode", "auto")),
        telling=cast(Telling, item.get("telling", "always")),
        skill=cast(str | None, item.get("skill")),
        from_chat=cast(str | None, item.get("from_chat")),
        paused_at=cast(str | None, item.get("paused_at")),
    )


def _urls(value: object) -> tuple[str, ...] | None:
    return None if value is None else tuple(cast(list[str], value))


def _in_week_order(days: list[str] | None) -> tuple[Weekday, ...]:
    if days is None:
        return WEEKDAYS
    return tuple(day for day in WEEKDAYS if day in days)


def _micro(dollars: float) -> int:
    return math.floor(dollars * 1_000_000)


def _is_whole(value: object) -> bool:
    # A TOML true reads as Python's True, which is an int too.
    return type(value) is int


def _is_number(value: object) -> bool:
    if type(value) is int:
        return True
    return type(value) is float and math.isfinite(value)


def _whole_in(low: int, high: int) -> Callable[[object], bool]:
    return lambda value: _is_whole(value) and low <= cast(int, value) <= high


def _check_id(value: object, limits: JobLimits) -> str | None:
    del limits
    if isinstance(value, str) and is_job_id(value):
        return None
    return (
        "id must be 1 to 40 characters of a to z, 0 to 9 and -, starting with a letter"
    )


def _check_times(value: object, limits: JobLimits) -> str | None:
    del limits
    wrong = "times must be a list of 1 to 24 different times HH:MM, 00:00 to 23:59"
    if not isinstance(value, list):
        return wrong
    times = cast(list[object], value)
    if not 1 <= len(times) <= 24 or len(set(map(repr, times))) != len(times):
        return wrong
    ok = all(isinstance(time, str) and _TIME.fullmatch(time) for time in times)
    return None if ok else wrong


def _check_days(value: object, limits: JobLimits) -> str | None:
    del limits
    wrong = (
        "days must be a list of 1 to 7 different days of"
        " mon, tue, wed, thu, fri, sat, sun"
    )
    if not isinstance(value, list):
        return wrong
    days = cast(list[object], value)
    if not 1 <= len(days) <= 7 or len(set(map(repr, days))) != len(days):
        return wrong
    return None if all(day in WEEKDAYS for day in days) else wrong


def _check_every(value: object, limits: JobLimits) -> str | None:
    del limits
    if not _whole_in(5, 1440)(value):
        return "every_minutes must be a whole number from 5 to 1440"
    if 1440 % cast(int, value):
        return "every_minutes must divide 1440"
    return None


def _check_once(value: object, limits: JobLimits) -> str | None:
    del limits
    wrong = "once must be a local time YYYY-MM-DD HH:MM, in the years 2000 to 2999"
    if not isinstance(value, str) or not _ONCE.fullmatch(value):
        return wrong
    try:
        datetime.strptime(value, "%Y-%m-%d %H:%M")
    except ValueError:
        return wrong
    return None


def _check_brief(value: object, limits: JobLimits) -> str | None:
    del limits
    if isinstance(value, str) and 1 <= len(value.strip()) <= MOST_BRIEF_CHARS:
        return None
    return "brief must be 1 to 4,000 characters, spaces at both ends not counted"


def _check_channel(value: object, limits: JobLimits) -> str | None:
    del limits
    # A dict lookup of a list or table would raise, so only text is looked up.
    if isinstance(value, str) and value in _CHANNELS:
        return None
    return "channel must be mac, phone, terminal or telegram"


def _check_mode(value: object, limits: JobLimits) -> str | None:
    del limits
    if value in _MODES:
        return None
    return "permission_mode must be auto, ask or read_only"


def _check_telling(value: object, limits: JobLimits) -> str | None:
    del limits
    if value in _TELLINGS:
        return None
    return "telling must be always or news_or_problem"


def _check_skill(value: object, limits: JobLimits) -> str | None:
    del limits
    if isinstance(value, str) and is_skill_name(value):
        return None
    return "skill must be a skill's name: 1 to 64 small letters, digits and hyphens"


def _check_from_chat(value: object, limits: JobLimits) -> str | None:
    del limits
    if isinstance(value, str) and is_id(value):
        return None
    return "from_chat must be the id of the chat that set the job up"


def _flag(key: str) -> _Check:
    def check(value: object, limits: JobLimits) -> str | None:
        del limits
        return None if isinstance(value, bool) else f"{key} must be true or false"

    return check


def _whole(key: str, low: int, high: int) -> _Check:
    def check(value: object, limits: JobLimits) -> str | None:
        del limits
        ok = _whole_in(low, high)(value)
        return None if ok else f"{key} must be a whole number from {low} to {high}"

    return check


def _budget(key: Literal["max_steps", "max_seconds"]) -> _Check:
    def check(value: object, limits: JobLimits) -> str | None:
        high = getattr(limits, key)
        ok = _whole_in(1, high)(value)
        return None if ok else f"{key} must be a whole number from 1 to {high}"

    return check


def _check_dollars(value: object, limits: JobLimits) -> str | None:
    high = limits.max_micro_dollars / 1_000_000
    wrong = f"max_dollars must be a number above 0 and at most {high:g}"
    if not _is_number(value):
        return wrong
    micro = _micro(cast(int | float, value))
    return None if 1 <= micro <= limits.max_micro_dollars else wrong


def _check_connector_tools(value: object, limits: JobLimits) -> str | None:
    del limits
    wrong = (
        "connector_tools must be a list of 0 to 64 different connector tool"
        " names, each <server>__<tool>"
    )
    if not isinstance(value, list):
        return wrong
    names = cast(list[object], value)
    if len(names) > 64 or len(set(map(repr, names))) != len(names):
        return wrong
    ok = all(
        isinstance(name, str) and _CONNECTOR_TOOL.fullmatch(name) for name in names
    )
    return None if ok else wrong


def _check_check(value: object, limits: JobLimits) -> str | None:
    del limits
    if value == CLAIMS or (isinstance(value, str) and is_job_id(value)):
        return None
    return f"check must be {CLAIMS}, or a check's name by the rule of an id"


def _check_wake_test(value: object, limits: JobLimits) -> str | None:
    del limits
    # Only a script can test for something new: the claims check is no file.
    if isinstance(value, str) and is_check_name(value):
        return None
    return f"wake_test must be a check's name by the rule of an id, not {CLAIMS}"


def _check_wake_urls(value: object, limits: JobLimits) -> str | None:
    del limits
    wrong = (
        f"wake_on_change must be a list of 1 to {MOST_WAKE_URLS} different"
        f" https:// addresses of at most {MOST_URL_CHARS:,} characters"
    )
    if not isinstance(value, list):
        return wrong
    urls = cast(list[object], value)
    if not 1 <= len(urls) <= MOST_WAKE_URLS or len(set(map(repr, urls))) != len(urls):
        return wrong
    ok = all(
        isinstance(url, str)
        and url.startswith("https://")
        and len(url) <= MOST_URL_CHARS
        for url in urls
    )
    return None if ok else wrong


def _check_code(value: object, limits: JobLimits) -> str | None:
    if limits.coding is None:
        return "code needs a [code] table in the settings"
    if isinstance(value, str) and value in limits.coding.repos:
        return None
    return "code must be the name of a repository in [[code.repos]]"


def _check_base(value: object, limits: JobLimits) -> str | None:
    del limits
    if isinstance(value, str) and is_branch_name(value):
        return None
    return "base must be a branch name git takes"


def _check_paused_at(value: object, limits: JobLimits) -> str | None:
    del limits
    if isinstance(value, str) and is_time_text(value):
        return None
    return "paused_at must be a time as 2026-12-17T07:30:00.000Z"


_CHECKS: tuple[tuple[str, _Check], ...] = (
    ("id", _check_id),
    ("times", _check_times),
    ("days", _check_days),
    ("every_minutes", _check_every),
    ("once", _check_once),
    ("brief", _check_brief),
    ("channel", _check_channel),
    ("private", _flag("private")),
    ("outside", _flag("outside")),
    # Before the budgets, which a repository's name changes the bounds of.
    ("code", _check_code),
    ("base", _check_base),
    ("catch_up_hours", _whole("catch_up_hours", 0, 168)),
    ("wait_hours", _whole("wait_hours", 1, 168)),
    ("max_steps", _budget("max_steps")),
    ("max_seconds", _budget("max_seconds")),
    ("max_dollars", _check_dollars),
    ("enabled", _flag("enabled")),
    ("connector_tools", _check_connector_tools),
    ("check", _check_check),
    ("wake_test", _check_wake_test),
    ("wake_on_change", _check_wake_urls),
    ("permission_mode", _check_mode),
    ("telling", _check_telling),
    ("skill", _check_skill),
    ("from_chat", _check_from_chat),
    ("paused_at", _check_paused_at),
)
_KEYS = frozenset(key for key, _ in _CHECKS)
_REQUIRED = frozenset({"id", "brief"})


def _problem(where: str, what: str) -> Failure:
    return _whole_line(f"jobs.toml: {where}: {what}.")


def _whole_line(line: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=line, source=_SOURCE)
