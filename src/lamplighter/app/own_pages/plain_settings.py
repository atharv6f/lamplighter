"""The settings kept in your own file: the time zone, new chats, notifications."""

from collections.abc import Mapping
from dataclasses import dataclass
from functools import partial
from typing import Any

from lamplighter.app.own_pages.page import NO_REQUEST_YET, Asking, Change
from lamplighter.app.own_pages.setting import ANY, Setting, cant_be, one_of
from lamplighter.app.owner import told_zone
from lamplighter.core import harness_texts
from lamplighter.ports import Failure, PageChange, PageStep
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    OwnerSettings,
    PrivacyKeepHereParams,
    PrivacyKeepHereReturns,
    PrivacySetKeepHereParams,
    SettingsGetParams,
    SettingsGetReturns,
    SettingsSetParams,
)

ZONE_NAME = "a time zone name, such as Europe/Lisbon"
ZONE_NOT_SET = "{zone}, which is this Mac's. None is set, and jobs need one"
_ZONE_LINE = "Your time zone is {to}."
_OFFLINE = "work_offline"


@dataclass(frozen=True, slots=True)
class _Choice:
    """A value as the model writes it, as it is saved, and what is so with it."""

    saved: str | bool
    line: str


def _switch(on: str, off: str) -> Mapping[str, _Choice]:
    return {"on": _Choice(True, on), "off": _Choice(False, off)}


@dataclass(frozen=True, slots=True)
class _Kept:
    # One field of your settings, and the values it may have.
    page: str
    field: str
    about: str
    choices: Mapping[str, _Choice]

    @property
    def can_be(self) -> str:
        return ", ".join(self.choices)


def _tells(field: str, about: str) -> _Kept:
    when = harness_texts.TOLD_WHEN[field]
    lines = _switch(
        f"You get a notification when {when}.", f"You get no notification when {when}."
    )
    return _Kept("notifications", field, f"a notification {about}", lines)


_THINKING = {"quick": "Quick", "normal": "Normal", "deep": "Deep"}
_ANSWERS = {"short": "Short", "normal": "Normal", "explain": "Explain"}
_KEPT: Mapping[str, _Kept] = {
    "work_while_plugged_in": _Kept(
        "general",
        "stay_awake",
        "the Mac doesn't sleep while it is on power, so jobs run on time",
        _switch(
            "Your Mac won't sleep while it is plugged in.",
            "Your Mac may sleep while it is plugged in.",
        ),
    ),
    "new_chats_thinking": _Kept(
        "general",
        "default_thinking",
        "how much the model thinks in a new chat",
        {
            each: _Choice(each, f"Thinking in new chats is {words}.")
            for each, words in _THINKING.items()
        },
    ),
    "new_chats_answers": _Kept(
        "general",
        "default_answers",
        "how long answers are in a new chat",
        {
            each: _Choice(each, f"Answers in new chats are {words}.")
            for each, words in _ANSWERS.items()
        },
    ),
    "new_chats_mode": _Kept(
        "general",
        "default_mode",
        "how much a new chat may do before it asks",
        {
            "read only": _Choice("read_only", "New chats only read."),
            "ask": _Choice("ask", "New chats ask before they change anything."),
            "auto": _Choice("auto", "New chats work without asking where they may."),
        },
    ),
    "notify_question": _tells("tell_questions", "when it needs the person's answer"),
    "notify_job_trouble": _tells("tell_job_trouble", "when a job can't do its work"),
    "notify_job_news": _tells("tell_job_news", "when a job has something to tell"),
    "notify_long_answer": _tells("tell_long_answers", "when a long answer is ready"),
}
_OFFLINE_CHOICES = _switch(
    "You work offline: nothing leaves this Mac but messages to your phone.",
    "You are no longer offline. What that turned off works as before: the web, your"
    " accounts and paid models.",
)


async def _settings(asking: Asking) -> SettingsGetReturns | Refusal | Failure:
    return await asking.acts.read(
        "settings.get", SettingsGetParams(), SettingsGetReturns
    )


def _shown(kept: _Kept, settings: OwnerSettings) -> str:
    saved = getattr(settings, kept.field)
    return next(name for name, each in kept.choices.items() if each.saved == saved)


async def _kept_now(kept: _Kept, asking: Asking) -> str | Refusal | Failure:
    found = await _settings(asking)
    if not isinstance(found, SettingsGetReturns):
        return found
    return _shown(kept, found.settings)


async def _kept_change(
    kept: _Kept, asking: Asking, name: str, to: str | None
) -> Change | str | Refusal | Failure:
    made = one_of(to, kept.choices)
    if made is None:
        return cant_be(name, to, kept.can_be)
    found = await _settings(asking)
    if not isinstance(found, SettingsGetReturns):
        return found
    now = _shown(kept, found.settings)
    shown = PageChange(
        line=kept.choices[made].line, page=kept.page, was=kept.choices[now].line
    )
    field: dict[str, Any] = {kept.field: kept.choices[made].saved}
    params = SettingsSetParams(rev=found.rev, request_id=NO_REQUEST_YET, **field)
    return _set("settings.set", params, shown, name, now, made)


async def _zone_now(asking: Asking) -> str | Refusal | Failure:
    settings = asking.acts.context.settings.held.get()
    zone = told_zone(settings).key
    # Every time in the chat is told in this Mac's zone while you set none, but a
    # job or a reminder is only saved in one you set.
    return zone if settings.zone else ZONE_NOT_SET.format(zone=zone)


async def _zone_change(
    asking: Asking, name: str, to: str | None
) -> Change | str | Refusal | Failure:
    found = await _settings(asking)
    if not isinstance(found, SettingsGetReturns):
        return found
    now, made = found.settings.zone or "", (to or "").strip()
    shown = PageChange(
        line=_ZONE_LINE.format(to=made),
        page="general",
        was=_ZONE_LINE.format(to=now) if now else None,
    )
    # The act says itself that a name is no zone.
    params = SettingsSetParams(zone=made, rev=found.rev, request_id=NO_REQUEST_YET)
    return _set("settings.set", params, shown, name, now, made)


async def _offline_now(asking: Asking) -> str | Refusal | Failure:
    return "on" if asking.acts.context.settings.held.get().keep_here else "off"


async def _offline_change(
    asking: Asking, name: str, to: str | None
) -> Change | str | Refusal | Failure:
    made = one_of(to, _OFFLINE_CHOICES)
    if made is None:
        return cant_be(name, to, ", ".join(_OFFLINE_CHOICES))
    found = await asking.acts.read(
        "privacy.keep_here", PrivacyKeepHereParams(), PrivacyKeepHereReturns
    )
    if not isinstance(found, PrivacyKeepHereReturns):
        return found
    now = "on" if found.on else "off"
    shown = PageChange(
        line=_OFFLINE_CHOICES[made].line, page="privacy", was=_OFFLINE_CHOICES[now].line
    )
    params = PrivacySetKeepHereParams(
        on=made == "on", held_hash=found.held_hash, request_id=NO_REQUEST_YET
    )
    return _set("privacy.set_keep_here", params, shown, name, now, made)


def _set(
    call: str, params: object, shown: PageChange, name: str, now: str, made: str
) -> Change:
    return Change(
        call=call,
        params=params,
        shown=shown,
        step=PageStep("set", name, made),
        now=now,
        made=made,
        # A zone you never set has no value to go back to.
        back=PageStep("set", name, now) if now else None,
        asks_after_outside=True,
    )


PLAIN_SETTINGS: Mapping[str, Setting] = {
    "time_zone": Setting(
        "general",
        "the zone times and jobs go by",
        ZONE_NAME,
        _zone_now,
        _zone_change,
        {ANY: _ZONE_LINE},
    ),
    **{
        name: Setting(
            kept.page,
            kept.about,
            kept.can_be,
            partial(_kept_now, kept),
            partial(_kept_change, kept),
            {value: each.line for value, each in kept.choices.items()},
        )
        for name, kept in _KEPT.items()
    },
    _OFFLINE: Setting(
        "privacy",
        "keeps all work on this Mac: no web, no paid model, no accounts",
        ", ".join(_OFFLINE_CHOICES),
        _offline_now,
        _offline_change,
        {value: each.line for value, each in _OFFLINE_CHOICES.items()},
    ),
}
