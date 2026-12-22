"""Builds each kind of channel the contract tests run against.

A test gives the lines a person types. Each kind turns them into a channel
that will deliver them, and can say what it has shown since. The terminal
reads them from a pipe and prints to a screen held in memory. Telegram
reads them from a fake Bot API, and its input never ends, as a bot's never does.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from lamplighter.adapters import CountingIds, ScriptedChannel, TerminalChannel
from lamplighter.adapters.telegram import TelegramChannel
from lamplighter.ports import Channel
from tests.fake_bot_api import OWNER_ID, FakeBotApi, MadeUpToken
from tests.fake_clock import FakeClock
from tests.kept_images import KEEP
from tests.run_history import inbound
from tests.terminal_kit import Screen, typed


@dataclass(frozen=True)
class Played:
    """A channel that will deliver the typed lines, and what it has shown.

    `count` is the number of lines, since a channel whose input never ends
    is read only that far.
    """

    channel: Channel
    shown: Callable[[], str]
    count: int
    finish: Callable[[], None] = lambda: None


def scripted(lines: Sequence[str]) -> Played:
    """Give the scripted channel, with one message for each line."""
    channel = ScriptedChannel(
        [inbound(f"line-{place}", line) for place, line in enumerate(lines)],
        FakeClock(),
    )
    return Played(
        channel, lambda: "\n".join(out.text for out in channel.sent), len(lines)
    )


def terminal(lines: Sequence[str]) -> Played:
    """Give the terminal channel, with the lines typed and the input ended."""
    keyboard = typed("".join(line + "\n" for line in lines).encode())
    screen = Screen()
    channel = TerminalChannel(
        "sess-a", FakeClock(), CountingIds(), keyboard.reader, screen
    )
    return Played(channel, screen.getvalue, len(lines), keyboard.done)


def telegram(lines: Sequence[str]) -> Played:
    """Give the Telegram channel, with each line a message from you."""
    clock = FakeClock()
    api = FakeBotApi(clock)
    for line in lines:
        api.message(line)
    channel = TelegramChannel(
        MadeUpToken(), OWNER_ID, lambda: ZoneInfo("UTC"), clock, KEEP, api.transport
    )
    return Played(channel, lambda: "\n".join(api.sent_texts()), len(lines))


KINDS: dict[str, Callable[[Sequence[str]], Played]] = {
    "scripted": scripted,
    "terminal": terminal,
    "telegram": telegram,
}
