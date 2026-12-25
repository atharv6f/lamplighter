"""What the service commands ask of the running service, over the owner link."""

import asyncio
from pathlib import Path

from lamplighter.adapters import OwnerSocketClient
from lamplighter.app.link_hello import greeted
from lamplighter.core import status_facts_of, status_text
from lamplighter.ports import owner_wire
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    SettingsGetReturns,
    StatusGetReturns,
)

STATUS_S = 10.0
NO_STATUS = "The service did not give its status within 10 seconds."
UNREAD = (
    "The service's status could not be read. It may run a different version"
    " of this program: run lamplighter service update."
)


async def ask_status(path: Path) -> str | None:
    """Give the running service's status, as lines, or None when no service runs.

    A service that refuses, as one still starting does, gives its refusal's
    words, since it is running. One that gives no status within ten
    seconds gives `NO_STATUS`, so a stuck service is not shown as gone.
    """
    link = OwnerSocketClient(path)
    try:
        return await asyncio.wait_for(_status(link), STATUS_S)
    except TimeoutError:
        return NO_STATUS
    finally:
        await link.close()


async def is_working(path: Path) -> bool:
    """Say whether the running service does the work of a chat or a job now.

    A service that is down, or that gives no status this version can read,
    counts as doing none: an update is what mends it.
    """
    link = OwnerSocketClient(path)
    try:
        return await asyncio.wait_for(_working(link), STATUS_S)
    except TimeoutError:
        return False
    finally:
        await link.close()


async def _working(link: OwnerSocketClient) -> bool:
    if await greeted(link) is not None:
        return False
    status = await link.read("status.get", {})
    if isinstance(status, Refusal):
        return False
    read = owner_wire.read_result(StatusGetReturns, status)
    return isinstance(read, StatusGetReturns) and bool(read.status.working)


async def _status(link: OwnerSocketClient) -> str | None:
    said = await greeted(link)
    if said is not None:
        # No service at all says nothing.
        return None if isinstance(said, Refusal) else said
    status = await link.read("status.get", {})
    if isinstance(status, Refusal):
        return status.message.text
    settings = await link.read("settings.get", {})
    if isinstance(settings, Refusal):
        return settings.message.text
    status_read = owner_wire.read_result(StatusGetReturns, status)
    settings_read = owner_wire.read_result(SettingsGetReturns, settings)
    if not isinstance(status_read, StatusGetReturns) or not isinstance(
        settings_read, SettingsGetReturns
    ):
        return UNREAD
    return status_text(status_facts_of(status_read.status, settings_read.settings))
