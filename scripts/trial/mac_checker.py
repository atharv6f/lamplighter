"""The checker's rules a run on the Mac is held to: the store, and what the script saw.

On the Mac the script sees only its own chat lines and the replies and
notices the owner link brought it. It never sees the model's requests,
the tools' world, the scheduler's ticks or Telegram, so the rules that
read those are left out, or run in their part that reads only the store:
a call answered once, and each change's ledger row against the log.
Every rule that reads only the store runs as in the simulation. The
messages rule runs on the lines the link took. Each reply the link brings
names its outbox row, so what the script noted is matched to rows by
their ids, with a child's rows in its root's chat.
"""

from collections import Counter
from collections.abc import Callable, Sequence

from lamplighter.core.session_roots import parent_of
from lamplighter.ports import Outbound, out_id_for
from scripts.trial.link_client import CHANNEL, Talk
from tests.invariants import (
    Saved,
    Seen,
    chains_whole,
    config_named,
    held,
    jobs_never_ask,
    log_whole,
    messages_once,
    of,
    outward_asked,
    questions_close,
    runs_end_once,
    saves_once,
    undos_end,
    wakes_once,
)
from tests.kill_kit import UNDO_TOOL, calls_wrong, ledger_wrong

# The rows a client on the Mac draws and marks: a question is shown by the
# watch's open questions instead, and its row is marked sent at once.
_DRAWN = ("reply", "notice")


def mac_problems(saved: Saved, talks: Sequence[Talk]) -> list[str]:
    """Give every rule the run broke, one line each, led by the rule's name.

    `talks` is what the script saw in each of its sessions: the lines the
    link took and the replies and notices it brought.
    """
    given = [native_id for talk in talks for native_id in talk.taken]
    noted = [out for talk in talks for out in talk.shown]
    sessions = sorted({talk.session_id for talk in talks if talk.session_id})
    seen = Seen(given=tuple((CHANNEL, native_id) for native_id in given))
    rows = {row.effect_id: row for row in saved.effects if row.action.tool != UNDO_TOOL}
    rules: list[tuple[str, Callable[[], list[str]]]] = [
        ("actions_logged", lambda: ledger_wrong(saved.every_event(), rows)),
        ("messages_once", lambda: messages_once(saved, seen)),
        # No tool start is seen, so this checks each call's results and
        # intents in the log, never a start the world saw.
        ("calls_answered", lambda: calls_wrong(saved.every_event(), ())),
        ("runs_end_once", lambda: runs_end_once(saved)),
        ("log_whole", lambda: log_whole(saved)),
        ("saves_once", lambda: saves_once(saved)),
        ("outward_asked", lambda: outward_asked(saved)),
        ("config_named", lambda: config_named(saved)),
        ("shown", lambda: noted_shown(saved, sessions, noted)),
        ("questions_close", lambda: questions_close(saved)),
        ("held", lambda: held(saved, Seen(shown=tuple(noted)))),
        ("chains_whole", lambda: chains_whole(saved)),
        ("jobs_never_ask", lambda: jobs_never_ask(saved)),
        ("undos_end", lambda: undos_end(saved)),
        ("wakes_once", lambda: wakes_once(saved)),
    ]
    return [f"{name}: {line}" for name, rule in rules for line in rule()]


def noted_shown(
    saved: Saved, sessions: Sequence[str], noted: Sequence[Outbound]
) -> list[str]:
    """What the script noted matches the outbox, and each reply in its sessions was.

    Each noted reply or notice is an outbox row, and one not marked as a
    second showing is noted at most once. Each reply not held, in a session
    whose root is one of `sessions`, has a row that was sent, and each
    reply or notice row of those chats that was sent was noted.
    """
    roots = _roots(saved)
    rows = {row.out.out_id: row for row in saved.outbox}
    firsts = Counter(out.out_id for out in noted if not out.maybe_duplicate)
    wrong = [
        f"{out.session_id}: a {out.kind} was noted that is in no outbox row"
        for out in noted
        if out.out_id not in rows
    ]
    wrong += [
        f"{rows[out_id].out.session_id}: {out_id} was noted {count} times unmarked"
        for out_id, count in sorted(firsts.items())
        if out_id in rows and count > 1
    ]
    for session_id in sorted(s for s in saved.events if roots[s] in sessions):
        wrong += _replies_wrong(saved, session_id)
    seen = {out.out_id for out in noted}
    wrong += [
        f"{row.out.session_id}: the sent {row.out.kind} {row.out.out_id}"
        " was never noted"
        for row in saved.outbox
        if row.out.kind in _DRAWN
        and row.state == "sent"
        and roots.get(row.out.session_id, row.out.session_id) in sessions
        and row.out.out_id not in seen
    ]
    return wrong


def _replies_wrong(saved: Saved, session_id: str) -> list[str]:
    # Each reply not held has a row, and the row was sent.
    rows = {row.out.out_id: row for row in saved.outbox}
    wrong: list[str] = []
    for ready in of(saved.events[session_id], "reply_ready"):
        if ready.payload.get("held") is True:
            continue
        row = rows.get(out_id_for(session_id, ready.seq))
        if row is None:
            wrong.append(f"{session_id}: the reply at {ready.seq} has no row")
        elif row.state != "sent":
            wrong.append(f"{session_id}: the reply at {ready.seq} is {row.state}")
    return wrong


def _roots(saved: Saved) -> dict[str, str]:
    # Each session's root, read from the parent its first event names, as
    # the sender reads it.
    parents = {
        session_id: parent_of(events[0].payload) if events else None
        for session_id, events in saved.events.items()
    }

    def root(session_id: str) -> str:
        parent = parents.get(session_id)
        return session_id if parent is None else root(parent)

    return {session_id: root(session_id) for session_id in parents}
