"""The replies the model is writing now, held for the link's `writing` signal.

Nothing here is saved. The loop tells the holder each time a step's
model call starts and each time more of its text arrives, and the holder
keeps only the newest text of each session, marked as the link sends
it. The signal hub reads it when it gathers, so a client is sent the
newest text and never a queue of pieces.

The text is marked as it grows, a piece at a time, since marking the
whole of it again for each piece would cost more the longer it grew.
Each signal still carries the whole text, so sending one costs more as
the reply grows, up to the length the link sends whole. Past that the
text sent stops changing, and no change is noted.

Only a session a lane carries is held. A helper's run, such as the
browser reader's, is made inside its parent's turn, so no lane carries
its session, and its text is never held, nor marked.
"""

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass

from lamplighter.core import ModelWriting
from lamplighter.core.link import marked, marked_longer
from lamplighter.ports import owner_records as records

_NOTHING = marked("", "model")


@dataclass(frozen=True, slots=True)
class LiveReply:
    """What one session's model call has written so far, as the link sends it."""

    run: str
    step: int
    text: records.MarkedText


class LiveReplies:
    """Holds the newest text of each session's model call."""

    def __init__(
        self, carried: Callable[[], Collection[str]], moved: Callable[[], None]
    ) -> None:
        """Start empty.

        `carried` gives the sessions the lanes carry now. `moved` is called
        after each change. Neither may wait.
        """
        self._carried = carried
        self._moved = moved
        self._held: dict[str, LiveReply] = {}

    def write(self, writing: ModelWriting) -> None:
        """Keep what a model call has written so far. A writing observer."""
        if writing.session_id not in self._carried():
            return
        held = self._held.get(writing.session_id)
        # A text that does not grow the one held, as a new call's, is
        # marked afresh.
        start = _NOTHING if held is None else held.text
        text = marked_longer(start, writing.text)
        reply = LiveReply(run=writing.run_id, step=writing.step, text=text)
        if reply != held:
            self._held[writing.session_id] = reply
            self._moved()

    def now(self) -> Mapping[str, LiveReply]:
        """Give the text of each session a lane carries, and forget the rest.

        A session no lane carries has no model call under way: its last
        text is saved in its log by now, or was cut short by a stop.
        """
        working = self._carried()
        for session_id in tuple(self._held):
            if session_id not in working:
                del self._held[session_id]
        return dict(self._held)
