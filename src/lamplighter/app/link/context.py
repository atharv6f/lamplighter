"""What a handler of the owner link is given, and the shape of a read's handler."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from lamplighter.app.link.feed import Feed
from lamplighter.ports import EventLog, Failure, Inbox
from lamplighter.ports.owner_records import Status


@dataclass(frozen=True)
class LinkContext:
    """The service's parts the link's handlers read.

    `log` gives the newest place in the log, which every answer carries.
    `status` gathers the service's status as it is now, or gives the
    failure of the store it read. `inbox` holds the messages no run has
    taken yet. `feed` gives a session's fold as the
    watches have it (`fold_of`), and waits until the fold shows what an
    act waits for (`wait_for`).
    """

    log: EventLog
    status: Callable[[], Awaitable[Status | Failure]]
    inbox: Inbox
    feed: Feed


# A read's handler: the context and the call's params, already read into
# the call's record by the gates, give the call's result record, a refusal
# the handler chose, or a store's failure. A failure is a fault: the link
# never lets its detail reach a client.
type ReadHandler = Callable[[LinkContext, Any], Awaitable[object]]
