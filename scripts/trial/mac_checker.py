"""The checker's rules a run on the Mac is held to: the store, and what the script saw.

On the Mac the script sees only its own chat lines and the frames the
socket shows it. It never sees the model's requests, the tools' world, the
scheduler's ticks or Telegram, so the rules that read those are left out,
or run in their part that reads only the store: a call answered once, and
each change's ledger row against the log. Every rule that reads only the
store runs as in the simulation. The messages rule runs on the lines the
socket took. A frame holds no outbox row's id, so frames are matched to
rows by their session, kind and text, with a child's rows in its root's
chat, as the sender shows them.
"""

from collections import Counter
from collections.abc import Callable, Sequence

from lamplighter.core.session_roots import parent_of
from lamplighter.ports import Outbound, out_id_for
from scripts.trial.socket_client import Talk
from tests.invariants import (
    Saved,
    Seen,
    chains_whole,
    config_named,
    held,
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

# A message as a chat shows it: the chat's session, its kind and its text.
type _Shown = tuple[str, str, str]


def mac_problems(saved: Saved, talks: Sequence[Talk]) -> list[str]:
    """Give every rule the run broke, one line each, led by the rule's name.

    `talks` is what the script saw in each of its sessions: the lines the
    socket took and the messages its frames showed.
    """
    given = [native_id for talk in talks for native_id in talk.taken]
    frames = [out for talk in talks for out in talk.shown]
    sessions = sorted({talk.session_id for talk in talks if talk.session_id})
    seen = Seen(given=tuple(("terminal", native_id) for native_id in given))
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
        ("shown", lambda: frames_shown(saved, sessions, frames)),
        ("questions_close", lambda: questions_close(saved)),
        ("held", lambda: held(saved, Seen(shown=tuple(frames)))),
        ("chains_whole", lambda: chains_whole(saved)),
        ("undos_end", lambda: undos_end(saved)),
        ("wakes_once", lambda: wakes_once(saved)),
    ]
    return [f"{name}: {line}" for name, rule in rules for line in rule()]


def frames_shown(
    saved: Saved, sessions: Sequence[str], frames: Sequence[Outbound]
) -> list[str]:
    """The frames match the outbox, and each reply in the script's sessions was shown.

    Each frame is of a row shown in its chat, and frames not marked as a
    second showing come at most once for each such row. Each reply not
    held, in a session whose root is one of `sessions`, has a row that was
    sent, and frames showed each text in each of those chats at least as
    often as rows of that text were sent there.
    """
    roots = _roots(saved)
    every = Counter(_key(roots, row.out) for row in saved.outbox)
    sent = Counter(_key(roots, row.out) for row in saved.outbox if row.state == "sent")
    times = Counter(_key(roots, out) for out in frames)
    firsts = Counter(_key(roots, out) for out in frames if not out.maybe_duplicate)
    wrong = [
        f"{key[0]}: a {key[1]} was shown that is in no outbox row"
        for key in sorted(times)
        if key not in every
    ]
    wrong += [
        f"{key[0]}: a {key[1]} was shown {count} times unmarked, for {every[key]} rows"
        for key, count in sorted(firsts.items())
        if key in every and count > every[key]
    ]
    for session_id in sorted(s for s in saved.events if roots[s] in sessions):
        wrong += _replies_wrong(saved, session_id)
    wrong += [
        f"{key[0]}: {count - times[key]} of {count} sent rows of a {key[1]}"
        " were never shown"
        for key, count in sorted(sent.items())
        if key[0] in sessions and times[key] < count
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


def _key(roots: dict[str, str], out: Outbound) -> _Shown:
    # A session the log does not hold yet is its own root.
    return (roots.get(out.session_id, out.session_id), out.kind, out.text)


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
