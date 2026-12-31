"""Settings, for a chat: the whole table, and changing one thing in it."""

from collections.abc import Mapping

from lamplighter.app.own_pages.limit_settings import LIMIT_SETTINGS
from lamplighter.app.own_pages.page import Asking, Change, Look
from lamplighter.app.own_pages.plain_settings import PLAIN_SETTINGS
from lamplighter.app.own_pages.setting import Setting
from lamplighter.app.own_pages.work_settings import (
    WORK_SETTINGS,
    model_lines,
    models_there,
)
from lamplighter.ports import Failure
from lamplighter.ports.owner_link import Refusal

SETTINGS: Mapping[str, Setting] = {**WORK_SETTINGS, **PLAIN_SETTINGS, **LIMIT_SETTINGS}
NO_SETTING = "There is no setting {what}. These are there: {names}."
# What no chat may change, by the page you do it on.
_ONLY_THEM = (
    "Only the person can do these, on the page named: keys for models (models), other"
    " saved keys (privacy), instructions for every chat (general), Touch ID, which is"
    " the fingerprint check, and what needs it (privacy), always allowed commands and"
    " opened folders (permissions), the phone (phone), accounts (connections),"
    " emptying Deleted (deleted). Sending, posting, sharing and deleting for good"
    " always ask, and no setting changes that."
)


async def look(asking: Asking) -> Look | Refusal | Failure:
    """Give every setting: what it is now, and what it may be."""
    lines: list[str] = []
    for name, setting in SETTINGS.items():
        now = await setting.now(asking)
        if not isinstance(now, str):
            return now
        about = setting.about[0].upper() + setting.about[1:]
        lines.append(f"{name}: {now}. {about}. Can be {setting.can_be}.")
    models = await models_there(asking)
    if not isinstance(models, tuple):
        return models
    return Look("\n".join([*lines, "Models:", model_lines(models), _ONLY_THEM]))


async def change(
    asking: Asking, what: str, to: str | None
) -> Change | str | Refusal | Failure:
    """Set the setting `what`."""
    setting = SETTINGS.get(what)
    if setting is None:
        return NO_SETTING.format(what=what, names=", ".join(SETTINGS))
    return await setting.change(asking, what, to)
