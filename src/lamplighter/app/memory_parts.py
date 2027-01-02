"""What the `lamplighter memory` commands work on, and how each writes a change."""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import TextIO

from lamplighter.core import escaped, source_lines, typed_answer
from lamplighter.ports import (
    ByYou,
    Clock,
    Event,
    Failure,
    MemoryItem,
    MemoryStore,
    utc_text,
)

CHANGED = "The item changed while you were looking. Run the command again."
NEEDS_TERMINAL = "This command needs a terminal."
# Who a change is said to be by when you make it with a command.
YOU_AT_TERMINAL = ByYou("terminal")


@dataclass(frozen=True)
class MemoryParts:
    """The store, the log, the clock and the terminal.

    `read_session` gives the saved events of one session, read only.
    `looks_secret` is the secret rule `remember` uses. `ask` prints a question
    and gives the line typed, or None at the end of input; it is None when
    there is no terminal, so no command can take a yes from a file or a pipe.
    """

    store: MemoryStore
    read_session: Callable[[str], Awaitable[tuple[Event, ...] | Failure]]
    looks_secret: Callable[[str], str | None]
    clock: Clock
    ask: Callable[[str], str | None] | None
    out: TextIO
    errors: TextIO

    def now(self) -> str:
        """Give the clock's time in the log's form."""
        return utc_text(self.clock.now())

    def say(self, text: str) -> None:
        """Print one line to the terminal."""
        print(text, file=self.out)

    def warn(self, text: str) -> None:
        """Print one line of a problem."""
        print(text, file=self.errors)


def item_line(item: MemoryItem) -> str:
    """Give an item as `list` shows it: id, status, type, privacy, date and text."""
    privacy = "this Mac only" if item.kept_here else "every chat"
    day = item.confirmed_at[:10]
    return (
        f"{item.id}  {item.status}  {item.type}  {privacy}  {day}  {escaped(item.text)}"
    )


def answer(parts: MemoryParts, question: str) -> str:
    """Ask the question, and give `yes`, `no`, or `skip` for any other line.

    Only the word itself counts, by the same rule as a yes to the agent's
    question: so nothing moves on a line that is not a plain yes or no.
    """
    if parts.ask is None:
        raise ValueError("a command that asks checks for a terminal first")
    typed = parts.ask(question)
    return (typed_answer(typed) if typed is not None else None) or "skip"


async def write_change(
    parts: MemoryParts, before: MemoryItem, after: MemoryItem
) -> bool:
    """Change one item as you, and say whether it was changed.

    A conflict means the item changed since it was shown, so the change is
    not made and the line says to run the command again.
    """
    changed = await parts.store.change(before, after, YOU_AT_TERMINAL)
    if isinstance(changed, Failure):
        parts.warn(CHANGED if changed.kind == "conflict" else changed.message)
        return False
    return True


async def shown_lines(
    parts: MemoryParts, item: MemoryItem, items: Sequence[MemoryItem]
) -> list[str]:
    """Give the lines that show one item whole, with what it replaces and its source."""
    lines = [
        item_line(item),
        f"  reason: {escaped(item.reason)}, from {item.source}, by {item.via}",
        f"  saved {item.created_at}, confirmed {item.confirmed_at},"
        f" changed {item.changed_at}",
    ]
    if item.tainted:
        lines.append("  first proposed after text from outside this Mac was read")
    if item.quote is not None:
        lines.append(f"  quote: {escaped(item.quote)}")
    named = by_id(items, item.replaces or "")
    if named is not None:
        lines.append(f"  replaces {named.id}: {escaped(named.text)}")
    if item.session_id is not None:
        lines.append(f"  from session {item.session_id}, reply {item.reply_seq}")
        events = await parts.read_session(item.session_id)
        if isinstance(events, Failure):
            lines.append(f"  The log could not be read: {events.message}")
        else:
            lines += [f"  {escaped(line)}" for line in source_lines(item, events)]
    return lines


def by_id(items: Sequence[MemoryItem], item_id: str) -> MemoryItem | None:
    """Give the item with this id, or None."""
    return next((item for item in items if item.id == item_id), None)
