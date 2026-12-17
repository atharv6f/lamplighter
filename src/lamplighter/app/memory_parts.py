"""What the `lamplighter memory` commands work on, and how each writes a change."""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import TextIO

from lamplighter.app.memory_writes import FactWrites, record_line
from lamplighter.core import escaped, source_lines, typed_answer
from lamplighter.ports import (
    Clock,
    Event,
    Failure,
    JsonObject,
    MemoryItem,
    MemoryStatus,
    MemoryStore,
    utc_text,
)

CHANGED = "The item changed while you were looking. Run the command again."
NEEDS_TERMINAL = "This command needs a terminal."


@dataclass(frozen=True)
class MemoryParts:
    """The store, its record of changes, the log, the clock and the terminal.

    `record` adds one line to `changes.jsonl`. `read_session` gives the
    saved events of one session, read only. `looks_secret` is the secret
    rule `remember` uses. `ask` prints a question and gives the line typed,
    or None at the end of input; it is None when there is no terminal, so
    no command can take a yes from a file or a pipe.
    """

    store: MemoryStore
    record: Callable[[JsonObject], None | Failure]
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
    privacy = "private" if item.private else "not private"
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
    parts: MemoryParts, before: MemoryItem, after: MemoryItem, command: str
) -> bool:
    """Change one item, then record it. Say whether both were written.

    A conflict means the item changed since it was shown, so the change is
    not made and the line says to run the command again.
    """
    changed = await parts.store.change(before, after)
    if isinstance(changed, Failure):
        parts.warn(CHANGED if changed.kind == "conflict" else changed.message)
        return False
    reason = "confirmed" if before.status == after.status else after.reason
    return record_change(parts, before.status, after, reason, command)


def record_change(
    parts: MemoryParts,
    was: MemoryStatus | None,
    after: MemoryItem,
    reason: str,
    command: str,
) -> bool:
    """Add the line for one change to `changes.jsonl`, and say whether it was added."""
    recorded = record_line(fact_writes(parts), was, after, reason, parts.now(), command)
    if isinstance(recorded, Failure):
        parts.warn(
            f"The change to {after.id} was made but not recorded: {recorded.message}"
        )
        return False
    return True


def fact_writes(parts: MemoryParts) -> FactWrites:
    """Give the parts the writes shared with the owner link work on."""
    return FactWrites(parts.store, parts.record, parts.looks_secret)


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
