"""Talks to the real `lamplighter chat` in a pty, as you would at the terminal.

Each message is typed, and its reply is read up to the prompt that follows
the reply's footer, so the footer is part of what is given back.
"""

from collections.abc import Sequence
from pathlib import Path

from lamplighter.adapters.terminal import PROMPT
from scripts.measure.lamplighter_cli import command_line
from tests.pty_terminal import CTRL_D, Terminal

# A chore of a few model calls and tool calls takes well under this.
REPLY_S = 600.0
FOOTER = "[Check: "
# A reply that waits in the outbox goes as soon as a chat attaches.
WAITING_S = 60.0
FOOTER_S = 5.0


def chat(settings: Path, session: str, messages: Sequence[str]) -> list[str]:
    """Type each message into one chat on `session`, and give each reply shown.

    The chat is left with Ctrl-D, so the store's lock is free after.
    """
    words = ("chat", "--session", session)
    terminal = Terminal.running(command_line(settings, *words))
    replies: list[str] = []
    try:
        at = terminal.wait_for(PROMPT)
        for text in messages:
            terminal.type(text.encode() + b"\n")
            footer = terminal.find(FOOTER, at, REPLY_S)
            if footer is None:
                raise SystemExit(f"No reply came. The screen:\n{terminal.seen}")
            end = terminal.wait_for(f"\n{PROMPT}", footer)
            replies.append(terminal.seen[at:end])
            print(terminal.seen[at:end])
            at = end
        terminal.type(CTRL_D)
        code = terminal.exit_code()
        if code != 0:
            raise SystemExit(
                f"The chat ended with {code}. The screen:\n{terminal.seen}"
            )
    finally:
        terminal.close()
    return replies


def waiting_reply(settings: Path, session: str) -> str:
    """Attach a chat to a job's session, and give the screen once its reply shows.

    The service sends a reply that waits for a terminal when a chat
    attaches, so this is how a terminal job's reply reaches you. Nothing
    is typed but Ctrl-D, so no run of yours starts in the session.
    """
    words = ("chat", "--session", session)
    terminal = Terminal.running(command_line(settings, *words))
    try:
        at = terminal.wait_for(PROMPT)
        footer = terminal.find(FOOTER, 0, WAITING_S)
        if footer is None:
            raise SystemExit(f"No waiting reply came. The screen:\n{terminal.seen}")
        # The reply's footer runs to the prompt shown again after it, if
        # one is; a few seconds is plenty for the rest of its lines.
        terminal.find(f"\n{PROMPT}", max(at, footer), FOOTER_S)
        screen = terminal.seen
        print(screen)
        terminal.type(CTRL_D)
        code = terminal.exit_code()
        if code != 0:
            raise SystemExit(f"The chat ended with {code}. The screen:\n{screen}")
    finally:
        terminal.close()
    return screen
