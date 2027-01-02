"""Sent and changed, for a chat: what left this Mac, by account and one by one."""

from collections.abc import Sequence
from datetime import datetime, timedelta

from lamplighter.app.link.outward_left import Left
from lamplighter.app.link.privacy_left import left_up_to, sums_of
from lamplighter.app.own_pages.accounts import called
from lamplighter.app.own_pages.page import Asking, Look, any_thing
from lamplighter.app.owner import told_zone
from lamplighter.core import Thing
from lamplighter.ports import Failure, LeftOut, PageLink, utc_text
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    OutwardSum,
    PrivacyLeftParams,
    SentChange,
    SentListParams,
    SentListReturns,
)

PAGE = "sent_and_changed"
NOTHING_LEFT = "Nothing left this Mac in this time."
MORE_LEFT = (
    "Only the newest changes are listed. The counts hold them all, and so does the"
    " page."
)
WEEK = 7
# Enough to name what was sent in a busy week. The counts hold the rest.
_MOST_SHOWN = 30
_WENT = {
    "model_call": "calls to a paid model",
    "page_read": "pages read",
    "web_search": "web searches",
    "phone_message": "messages to the phone",
    "heartbeat": "signs of life",
    "push": "pushes",
    "other": "other calls",
}


class _Chats:
    """The chats that things left from, each looked up once."""

    def __init__(self, asking: Asking) -> None:
        self._asking = asking
        self._found: dict[str, Thing | None] = {}

    async def of(self, session_id: str) -> Thing | None | Failure:
        if session_id not in self._found:
            found = await any_thing(self._asking, "chat", session_id)
            if isinstance(found, Failure):
                return found
            self._found[session_id] = found
        return self._found[session_id]

    async def is_told(self, session_id: str | None) -> bool | Failure:
        """Say whether the asker may know of what left from this chat."""
        if session_id is None or self._asking.knows_kept:
            return True
        found = await self.of(session_id)
        if isinstance(found, Failure):
            return found
        # Nothing says of a chat that is gone whether it was kept on this Mac.
        return found is not None and not found.kept_here


async def look(asking: Asking, days: int) -> Look | Refusal | Failure:
    """Give what left this Mac in the last `days`: counts, then what was changed."""
    now = asking.acts.context.clock.now()
    since = utc_text(now - timedelta(days=days))
    chats = _Chats(asking)
    counts = await _counts(asking, chats, since, utc_text(now + timedelta(seconds=1)))
    if isinstance(counts, Failure):
        return counts
    found = await asking.acts.read(
        "sent.list", SentListParams(limit=_MOST_SHOWN), SentListReturns
    )
    if not isinstance(found, SentListReturns):
        return found
    changes = [each for each in found.changes if each.at >= since]
    # Said only of this time: the page may hold older ones too.
    cut = found.next is not None and len(changes) == len(found.changes)
    told: list[SentChange] = []
    left_out: dict[str, LeftOut] = {}
    outside = False
    for change in changes:
        may = await chats.is_told(change.session)
        chat = await chats.of(change.session)
        if isinstance(may, Failure):
            return may
        if isinstance(chat, Failure):
            return chat
        if may:
            told.append(change)
            outside = outside or chat is None or chat.outside
        elif chat is not None:
            left_out[chat.name.id] = LeftOut("chat", chat.name.id, chat.title)
    lines = [_count_line(asking, each) for each in counts]
    lines += [_change_line(asking, each) for each in told]
    if cut:
        lines.append(MORE_LEFT)
    links = tuple(_row(asking, each) for each in counts if each.outward_kind in _ROWS)
    text = "\n".join(lines) if lines else NOTHING_LEFT
    page = PageLink(PAGE, "Sent and changed")
    return Look(text, (*links, page), tuple(left_out.values()), outside)


# Only what was done in your accounts has a row. The rest is on the page.
_ROWS = ("connector_call",)


async def _counts(
    asking: Asking, chats: _Chats, since: str, to: str
) -> Sequence[OutwardSum] | Failure:
    context = asking.acts.context
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    found = await left_up_to(context, PrivacyLeftParams(from_=since, to=to), head)
    if isinstance(found, Failure):
        return found
    told: list[Left] = []
    for each in found:
        may = await chats.is_told(each.entry.session)
        if isinstance(may, Failure):
            return may
        if may:
            told.append(each)
    return sums_of(told)


def _count_line(asking: Asking, each: OutwardSum) -> str:
    if each.outward_kind == "connector_call":
        done = "changes" if each.changes else "reads"
        return f"{called(asking, each.to)}: {each.count} {done}"
    return f"{_WENT[each.outward_kind]}, {each.to}: {each.count}"


def _row(asking: Asking, each: OutwardSum) -> PageLink:
    account = called(asking, each.to)
    done = "changes" if each.changes else "reads"
    return PageLink(
        "connections", account, each.to, f"{each.count} {done}", note_outside=False
    )


def _change_line(asking: Asking, change: SentChange) -> str:
    zone = told_zone(asking.acts.context.settings.held.get())
    at = datetime.fromisoformat(change.at).astimezone(zone)
    parts = [f"{at:%Y-%m-%d %H:%M} {change.label}"]
    if change.account is not None:
        parts.append(f"in {called(asking, change.account)}")
    if change.about is not None:
        parts.append(f"about {change.about.text!r}")
    if change.to is not None:
        parts.append(f"to {change.to.text!r}")
    if change.job is not None:
        parts.append("for a job")
    parts.append({"not_asked": "without asking"}.get(change.yes, "after a yes"))
    if change.undone_at is not None:
        parts.append("and it was put back")
    elif change.state == "unknown":
        parts.append("and nobody can say whether it happened")
    return " ".join(parts)
