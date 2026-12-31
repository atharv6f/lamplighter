"""What a handler of the owner link is given, and the shape of a read's handler."""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from lamplighter.app.config_record import DraftReader, draft_now
from lamplighter.app.link.feed import Feed
from lamplighter.app.link.live_replies import LiveReply
from lamplighter.app.link.live_thinking import LiveThought
from lamplighter.app.link.long_work import LongWork
from lamplighter.app.link.own_parts import OwnParts
from lamplighter.app.link.settings_parts import SettingsParts
from lamplighter.app.link.signals import SignalHub
from lamplighter.core import ProofsNow, ReplyPlaces, auto_mode, no_key
from lamplighter.ports import Clock, EventLog, Failure, Inbox, Outbox
from lamplighter.ports.owner_records import (
    AttentionEntry,
    CollectionName,
    CommentWork,
    PermissionMode,
    Rev,
    Status,
)


async def _nothing_counted(key_id: str, at: str) -> Failure | None:
    # Where no key can be anchored, no signature is ever taken to count.
    del key_id, at
    return None


@dataclass(frozen=True)
class LinkContext:
    """The service's parts the link's handlers read.

    `log` gives the newest place in the log, which every answer carries.
    `status` gathers the service's status as it is now, or gives the
    failure of the store it read. `inbox` holds the messages no run has
    taken yet. `feed` gives a session's fold as the
    watches have it (`fold_of`), and waits until the fold shows what an
    act waits for (`wait_for`). `signals` tells every caught-up watch
    of a change of state no event carries. `ahead` gives, for each
    session in a lane's line, how many sessions are ahead of it.
    `outbox` holds every message to you, and `places` gives the place
    each is shown in now. `clock` gives the time a change is saved at.
    `settings` holds your own settings, which the capability `settings`
    reads and changes. `default_mode` gives your default permission mode
    now, which a new chat starts in. `marks` holds the function that works
    out each collection's mark, by the collection, for each capability
    that registered one: a collection with none is named nowhere.
    `attention` holds the source of each kind of attention entry built so
    far. `operations` runs the long work acts start, and holds its rows.
    `own` holds each capability's own parts, which its wire gave: a
    handler finds its own with `own.get(<its parts' type>)`. `proofs`
    gives what a strong yes is taken with now, and checks a signature.
    `key_used(key_id, at)` counts one confirmation a key signed, under the
    act lock; a link where no key can be anchored leaves both out.
    `writing` gives, for each session whose model is writing a reply now,
    what it has written so far, `thinking` what it thinks, and `comments`
    what is being done for each comment worked on now; a link where no run is
    made, such as the reader's, leaves all three out. `draft` reads
    your draft from a settings file: from its files at each call, except in one
    pass of the marks, which reads each file once.
    """

    log: EventLog
    status: Callable[[], Awaitable[Status | Failure]]
    inbox: Inbox
    feed: Feed
    signals: SignalHub
    ahead: Callable[[], Mapping[str, int]]
    outbox: Outbox
    places: ReplyPlaces
    clock: Clock
    settings: SettingsParts
    operations: LongWork
    default_mode: Callable[[], PermissionMode] = auto_mode
    marks: Mapping[CollectionName, "MarkOf"] = field(
        default_factory=dict[CollectionName, "MarkOf"]
    )
    attention: Sequence["AttentionSource"] = ()
    own: OwnParts = field(default_factory=OwnParts)
    proofs: Callable[[], ProofsNow] = no_key
    key_used: Callable[[str, str], Awaitable[Failure | None]] = _nothing_counted
    writing: Callable[[], Mapping[str, LiveReply]] = dict[str, LiveReply]
    thinking: Callable[[], Mapping[str, LiveThought]] = dict[str, LiveThought]
    comments: Callable[[], Mapping[str, CommentWork]] = dict[str, CommentWork]
    draft: DraftReader = draft_now


# A collection's mark: a hash of what its reads show, worked out as it is
# now, or the failure of the store it read.
type MarkOf = Callable[[LinkContext], Awaitable[Rev | Failure]]

# A source of the attention list: the entries of one kind as they are now,
# or the failure of the store it read.
type AttentionSource = Callable[
    [LinkContext], Awaitable[Sequence[AttentionEntry] | Failure]
]


# A read's handler: the context and the call's params, already read into
# the call's record by the gates, give the call's result record, a refusal
# the handler chose, or a store's failure. A failure is a fault: the link
# never lets its detail reach a client.
type ReadHandler = Callable[[LinkContext, Any], Awaitable[object]]
