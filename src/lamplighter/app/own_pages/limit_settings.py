"""The limits on what work may cost and how long it may take."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
from functools import partial

from lamplighter.app.own_pages.page import NO_REQUEST_YET, Asking, Change
from lamplighter.app.own_pages.setting import ANY, NONE, Setting, cant_be
from lamplighter.core import harness_texts
from lamplighter.ports import Failure, PageChange, PageStep
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    UsageLimitsParams,
    UsageLimitsReturns,
    UsageSetLimitsParams,
)

PAGE = "usage"
_MILLIONTHS = 1_000_000


@dataclass(frozen=True, slots=True)
class _Unit:
    """How a limit is written: from the model's text, and back to a text.

    `as_given` is what a line says of a text the model wrote, before it is read.
    """

    can_be: str
    read: Callable[[str], int | None]
    write: Callable[[int], str]
    as_given: str = "{to}"


@dataclass(frozen=True, slots=True)
class _Limit:
    field: str
    unit: _Unit
    about: str
    line: str
    no_limit: str


def _number(text: str) -> Decimal | None:
    # The bounds are the act's own to check. A text that is no number is this one's.
    try:
        found = Decimal(text.replace(",", ""))
    except InvalidOperation:
        return None
    return found if found.is_finite() and abs(found) < _MILLIONTHS else None


def _dollars(text: str) -> int | None:
    found = _number(text.removeprefix("$").removesuffix("dollars").strip())
    # To the cent, which is as fine as an amount is ever shown.
    return None if found is None else round(found * 100) * (_MILLIONTHS // 100)


def _whole(text: str) -> int | None:
    found = _number(text)
    return None if found is None or found != int(found) else int(found)


def _minutes(text: str) -> int | None:
    if text.endswith("seconds"):
        return _whole(text.removesuffix("seconds").strip())
    found = _whole(text.removesuffix("s").removesuffix("minute").strip())
    return None if found is None else found * 60


def _minutes_text(seconds: int) -> str:
    # A limit written into the file by hand may be no whole number of minutes.
    if seconds % 60:
        return f"{seconds} seconds"
    return "1 minute" if seconds == 60 else f"{seconds // 60} minutes"


_DOLLARS = _Unit(
    "an amount in dollars, or none",
    _dollars,
    lambda amount: f"${harness_texts.dollars(amount)}",
)
_COUNT = _Unit("a whole number, or none", _whole, str)
_MINUTES = _Unit(
    "minutes, or none",
    _minutes,
    _minutes_text,
    "{to}, in minutes where no unit is named",
)
_LIMITS: Mapping[str, _Limit] = {
    "day_spend_limit": _Limit(
        "day_cost",
        _DOLLARS,
        "the most all work may cost in a day",
        "Work may cost up to {to} in a day.",
        "There is no limit on what work costs in a day.",
    ),
    "day_runs_limit": _Limit(
        "day_runs",
        _COUNT,
        "the most answers and job runs in a day",
        "At most {to} answers and job runs start in a day.",
        "There is no limit on how much runs in a day.",
    ),
    "answer_spend_limit": _Limit(
        "run_cost",
        _DOLLARS,
        "the most one answer or job run may cost",
        "One answer or job run may cost up to {to}.",
        "There is no limit on what one answer costs.",
    ),
    "answer_time_limit": _Limit(
        "run_seconds",
        _MINUTES,
        "the longest one answer or job run may take",
        "One answer or job run stops after {to}.",
        "There is no limit on how long one answer takes.",
    ),
}


def _line(limit: _Limit, value: str) -> str:
    return limit.no_limit if value == NONE else limit.line.format(to=value)


async def _usage(asking: Asking) -> UsageLimitsReturns | Refusal | Failure:
    return await asking.acts.read(
        "usage.limits", UsageLimitsParams(), UsageLimitsReturns
    )


def _written(limit: _Limit, usage: UsageLimitsReturns) -> str:
    amount: int | None = getattr(usage.limits, limit.field)
    return NONE if amount is None else limit.unit.write(amount)


async def _now(limit: _Limit, asking: Asking) -> str | Refusal | Failure:
    found = await _usage(asking)
    return _written(limit, found) if isinstance(found, UsageLimitsReturns) else found


async def _change(
    limit: _Limit, asking: Asking, name: str, to: str | None
) -> Change | str | Refusal | Failure:
    said = (to or "").strip().casefold()
    no_limit = said in (NONE, "no limit")
    amount = None if no_limit else limit.unit.read(said)
    if not no_limit and (amount is None or amount <= 0):
        return cant_be(name, to, limit.unit.can_be)
    found = await _usage(asking)
    if not isinstance(found, UsageLimitsReturns):
        return found
    now = _written(limit, found)
    made = NONE if amount is None else limit.unit.write(amount)
    wanted = replace(found.limits, **{limit.field: amount})
    return Change(
        call="usage.set_limits",
        params=UsageSetLimitsParams(limits=wanted, request_id=NO_REQUEST_YET),
        shown=PageChange(line=_line(limit, made), page=PAGE, was=_line(limit, now)),
        step=PageStep("set", name, made),
        now=now,
        made=made,
        back=PageStep("set", name, now),
        asks_after_outside=True,
    )


LIMIT_SETTINGS: Mapping[str, Setting] = {
    name: Setting(
        PAGE,
        limit.about,
        limit.unit.can_be,
        partial(_now, limit),
        partial(_change, limit),
        {NONE: limit.no_limit, ANY: limit.line.format(to=limit.unit.as_given)},
    )
    for name, limit in _LIMITS.items()
}
