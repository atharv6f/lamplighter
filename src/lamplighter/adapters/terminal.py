"""The terminal channel: lines you type come in, replies are printed."""

import asyncio
import os
import threading
from collections.abc import AsyncGenerator, Callable
from functools import partial
from typing import Literal, TextIO

from lamplighter.ports import (
    Capabilities,
    Clock,
    DeliveryReceipt,
    Failure,
    IdSource,
    Inbound,
    Outbound,
    Sender,
    utc_text,
)

CHANNEL = "terminal"
_TERMINAL = Capabilities(buttons=False, edits=False, leaves_mac=False)
PROMPT = "> "
REPEAT_LINE = "(This may be a repeat.)"
_STOP = "stop"
_STOP_WORDS = (_STOP, "/" + _STOP)
# Words a chat program commonly leaves on. A line meant only to leave
# would otherwise go to the model as a message, and cost a model call.
_LEAVE_WORDS = ("/exit", "/quit")
_SOURCE = "Channel/terminal"
_READ_BYTES = 65_536
# Characters that move the cursor, hide text or reorder it. A newline and a
# tab are kept, so a reply keeps its shape, and so are emoji and the
# zero-width joiners they are made with.
_CONTROLS = {
    code for code in (*range(0x20), *range(0x7F, 0xA0)) if chr(code) not in "\n\t"
}
_DIRECTION = {0x061C, 0x200E, 0x200F, *range(0x202A, 0x202F), *range(0x2066, 0x206A)}


class TerminalChannel:
    """One session's conversation in a terminal. Satisfies Channel.

    Each line is one message. A line that is `stop` or `/stop`, in any case
    and with spaces around it, is a stop. A line that is `/exit` or `/quit`,
    the same way, ends the input, as its end does. A blank line is ignored. Input is
    read on a daemon thread, so a line can arrive while a run is going on,
    and the thread never keeps the process alive. `ack` does nothing,
    because a terminal cannot give a line again.
    """

    def __init__(
        self,
        session_id: str,
        clock: Clock,
        ids: IdSource,
        reader: int,
        writer: TextIO,
    ) -> None:
        """Read lines from the file descriptor `reader`, and print to `writer`."""
        self._session_id = session_id
        self._clock = clock
        self._ids = ids
        self._reader = reader
        self._writer = writer

    async def receive(self) -> AsyncGenerator[Inbound]:
        """Yield each line that has visible text, until the input ends or you leave."""
        loop = asyncio.get_running_loop()
        lines: asyncio.Queue[str | None] = asyncio.Queue()
        reading = threading.Thread(
            target=read_lines,
            args=(
                partial(os.read, self._reader, _READ_BYTES),
                partial(_hand_over, loop, lines.put_nowait),
            ),
            daemon=True,
        )
        reading.start()
        while (line := await lines.get()) is not None:
            if not line.strip():
                continue
            word = line.strip().lower()
            if word in _LEAVE_WORDS:
                # The reading thread is left blocked on the input, unlike at
                # its end. That is safe: it is a daemon, it stops once the
                # loop is closed, and nothing else in this process reads the
                # input. A line typed after this is dropped.
                return
            if word in _STOP_WORDS:
                yield self.stop_message()
            else:
                yield self._inbound("message", line, None)

    def stop_message(self) -> Inbound:
        """Give a new stop for the session, as typing `stop` would."""
        return self._inbound("command", _STOP, _STOP)

    def _inbound(
        self, kind: Literal["message", "command"], text: str, command: str | None
    ) -> Inbound:
        now = utc_text(self._clock.now())
        return Inbound(
            channel=CHANNEL,
            native_id=self._ids.new_id(),
            conversation=self._session_id,
            sender=Sender(id="local", verified=True),
            kind=kind,
            text=text,
            sent_at=now,
            received_at=now,
            command=command,
        )

    @property
    def capabilities(self) -> Capabilities:
        """Say that a terminal has no buttons, no edits, and stays on this Mac."""
        return _TERMINAL

    async def ack(self, native_id: str) -> None:
        """Do nothing: a typed line is never given again."""
        del native_id

    async def show_progress(self, run_id: str, text: str) -> None:
        """Do nothing: the lines of a run are not shown at a terminal."""
        del run_id, text

    async def send(self, out: Outbound) -> DeliveryReceipt | Failure:
        """Print the message. Each line of a notice or a question is in square brackets.

        A question has no buttons here: its text says to type yes or no.
        """
        harness = out.kind in ("notice", "approval_request")
        text = _bracketed(out.text) if harness else out.text
        if out.maybe_duplicate:
            text = f"{REPEAT_LINE}\n{text}"
        try:
            self.show_line(text)
        except OSError as error:
            # The text may be partly on the screen, so it may have been seen.
            return Failure(
                kind="unavailable",
                effect="unknown",
                message=f"The terminal could not be written to: {error}",
                source=_SOURCE,
            )
        return DeliveryReceipt(at=utc_text(self._clock.now()))

    def show_line(self, text: str) -> None:
        """Print one line of the app's own, such as a progress line.

        Every text printed passes through `shown`, a reply's too.
        """
        self._writer.write(shown(text) + "\n")
        self._writer.flush()

    def show_prompt(self) -> None:
        """Print the prompt, to say the agent waits for you."""
        self._writer.write(PROMPT)
        self._writer.flush()


def shown(text: str) -> str:
    """Give the text with each control and direction character as an escape.

    A control character below U+0020, but the newline and the tab, and one
    from U+007F to U+009F, is shown as `\\x` and two hex digits. A direction
    control is shown as `\\u` and four. Hex digits are small letters.
    """
    return "".join(_escaped(character) for character in text)


def _escaped(character: str) -> str:
    code = ord(character)
    if code in _CONTROLS:
        return f"\\x{code:02x}"
    if code in _DIRECTION:
        return f"\\u{code:04x}"
    return character


def read_lines(
    read: Callable[[], bytes], hand_over: Callable[[str | None], bool]
) -> None:
    """Read until the input ends, handing over each line and then None.

    The input is split at the line break byte and each line is decoded on
    its own, with bytes that are not UTF-8 replaced. So a read that ends in
    the middle of a character cannot break a line. Text with no line break
    before the end is still one last line. An error from the read is the
    end of input. Reading stops early once `hand_over` says no one listens.
    """
    rest = b""
    while chunk := _read_or_end(read):
        *whole, rest = (rest + chunk).split(b"\n")
        for line in whole:
            if not hand_over(line.decode("utf-8", errors="replace")):
                return
    if rest and not hand_over(rest.decode("utf-8", errors="replace")):
        return
    hand_over(None)


def _read_or_end(read: Callable[[], bytes]) -> bytes:
    try:
        return read()
    except OSError:
        # A terminal that has gone away answers a read with an error, such
        # as EIO once its window is closed. Nothing more can come from it.
        return b""


def _hand_over(
    loop: asyncio.AbstractEventLoop, put: Callable[[str | None], None], line: str | None
) -> bool:
    try:
        loop.call_soon_threadsafe(put, line)
    except RuntimeError:
        # The loop is closed: the process is leaving, and no one reads now.
        return False
    return True


def _bracketed(text: str) -> str:
    # A blank line stays blank, and a line in brackets already, as each line
    # of the footer under a reply is, gets no second pair.
    return "\n".join(
        line
        if not line or (line.startswith("[") and line.endswith("]"))
        else f"[{line}]"
        for line in text.split("\n")
    )
