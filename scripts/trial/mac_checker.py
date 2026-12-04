"""The checker's rules a run on the Mac is held to: the store, and what the script saw.

On the Mac the script sees only its own chat lines and the frames the
socket shows it. It never sees the model's requests, the tools' world, the
scheduler's ticks or Telegram, so the rules that read those are left out.
Every rule that reads only the store runs as in the simulation. Of the
rest, the messages rule runs on the lines the socket took, and a frame
holds no outbox row's id, so a reply in the script's own sessions counts
as shown when its row is sent and a frame of that session showed its text.
"""

from collections.abc import Callable, Sequence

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


def mac_problems(saved: Saved, talks: Sequence[Talk]) -> list[str]:
    """Give every rule the run broke, one line each, led by the rule's name.

    `talks` is what the script saw in each of its sessions: the lines the
    socket took and the messages its frames showed.
    """
    given = [native_id for talk in talks for native_id in talk.taken]
    frames = [out for talk in talks for out in talk.shown]
    sessions = sorted({talk.session_id for talk in talks if talk.session_id})
    seen = Seen(given=tuple(("terminal", native_id) for native_id in given))
    shown_seen = Seen(shown=tuple(frames))
    rules: list[tuple[str, Callable[[], list[str]]]] = [
        ("messages_once", lambda: messages_once(saved, seen)),
        ("runs_end_once", lambda: runs_end_once(saved)),
        ("log_whole", lambda: log_whole(saved)),
        ("saves_once", lambda: saves_once(saved)),
        ("outward_asked", lambda: outward_asked(saved)),
        ("config_named", lambda: config_named(saved)),
        ("shown", lambda: replies_shown(saved, sessions, frames)),
        ("questions_close", lambda: questions_close(saved)),
        ("held", lambda: held(saved, shown_seen)),
        ("chains_whole", lambda: chains_whole(saved)),
        ("undos_end", lambda: undos_end(saved)),
        ("wakes_once", lambda: wakes_once(saved)),
    ]
    return [f"{name}: {line}" for name, rule in rules for line in rule()]


def replies_shown(
    saved: Saved, sessions: Sequence[str], frames: Sequence[Outbound]
) -> list[str]:
    """Each reply not held, in a session of the script, was sent and shown there."""
    rows = {row.out.out_id: row for row in saved.outbox}
    texts = {(out.session_id, out.text) for out in frames}
    wrong: list[str] = []
    for session_id in sessions:
        for ready in of(saved.events.get(session_id, ()), "reply_ready"):
            if ready.payload.get("held") is True:
                continue
            row = rows.get(out_id_for(session_id, ready.seq))
            if row is None:
                wrong.append(f"{session_id}: the reply at {ready.seq} has no row")
            elif row.state != "sent":
                wrong.append(f"{session_id}: the reply at {ready.seq} is {row.state}")
            elif (session_id, row.out.text) not in texts:
                wrong.append(f"{session_id}: the reply at {ready.seq} was never shown")
    return wrong
