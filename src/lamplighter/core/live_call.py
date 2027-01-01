"""Tells what one model call writes and thinks, while its stream is read."""

from lamplighter.core.observers import (
    ModelThinking,
    ModelWriting,
    Observers,
    tell_at_once,
)
from lamplighter.ports import (
    Clock,
    ModelEvent,
    ReasoningTextEvent,
    TextEvent,
    utc_text,
)


class LiveCall:
    """What a step's call has given so far. Every piece is told as it comes."""

    def __init__(
        self,
        observers: Observers,
        clock: Clock,
        session_id: str,
        run_id: str,
        step: int,
    ) -> None:
        """Say that the call starts, with nothing written yet."""
        self._observers = observers
        self._clock = clock
        self._of = (session_id, run_id, step)
        self._since = utc_text(clock.now())
        self._text = _SoFar()
        self._thinking = _SoFar()
        self._thinks = False
        tell_at_once(observers.writing, ModelWriting(*self._of, ""))

    def take(self, event: ModelEvent) -> None:
        """Tell what this event adds, and that the thinking is over once it is."""
        if isinstance(event, ReasoningTextEvent):
            self._thinks = True
            self._thinking.add(event)
            self._tell_thinking(until=None)
            return
        if self._thinks:
            self._thinks = False
            self._tell_thinking(until=utc_text(self._clock.now()))
        if isinstance(event, TextEvent):
            self._text.add(event)
            record = ModelWriting(*self._of, self._text.text)
            tell_at_once(self._observers.writing, record)

    def _tell_thinking(self, until: str | None) -> None:
        record = ModelThinking(*self._of, self._thinking.text, self._since, until)
        tell_at_once(self._observers.thinking, record)


class _SoFar:
    # The text of a reply as it streams in, with its text parts joined by a
    # blank line, as the reply's final text joins them. A piece of a new
    # part starts that part. Pieces arrive in order, so a part never
    # resumes after the next one starts.

    def __init__(self) -> None:
        self.text = ""
        self._part: int | None = None

    def add(self, piece: TextEvent | ReasoningTextEvent) -> None:
        if self._part is not None and piece.index != self._part and self.text:
            self.text += "\n\n"
        self._part = piece.index
        self.text += piece.text
