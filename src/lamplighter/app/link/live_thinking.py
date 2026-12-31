"""What a model thinks now, as the link sends it: for a chat and for a comment.

Nothing here is saved. Only the end of a long thought is sent, since that is
what a person watching reads, and a thought can grow past any limit. So each
signal is small, however long the model thinks.
"""

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, replace

from lamplighter.core import ModelThinking, Observers, ToolCallEnded
from lamplighter.core.link import marked
from lamplighter.ports import owner_records as records

# The most characters of a thought that are sent.
MOST_CHARS = 4_000


@dataclass(frozen=True, slots=True)
class LiveThought:
    """What one session's model call thinks, as the link sends it."""

    run: str
    step: int
    thinking: records.ThoughtSoFar


class LiveThoughts:
    """Holds what each session's model thinks in its newest call."""

    def __init__(
        self, carried: Callable[[], Collection[str]], moved: Callable[[], None]
    ) -> None:
        """Start empty.

        `carried` gives the sessions the lanes carry now. `moved` is called
        after each change. Neither may wait.
        """
        self._carried = carried
        self._moved = moved
        self._held: dict[str, LiveThought] = {}

    def think(self, thinking: ModelThinking) -> None:
        """Keep what a model call has thought so far. A thinking observer."""
        if thinking.session_id not in self._carried():
            return
        thought = LiveThought(thinking.run_id, thinking.step, _as_sent(thinking))
        self._held[thinking.session_id] = thought
        self._moved()

    def now(self) -> Mapping[str, LiveThought]:
        """Give the thought of each session a lane carries, and forget the rest."""
        working = self._carried()
        for session_id in tuple(self._held):
            if session_id not in working:
                del self._held[session_id]
        return dict(self._held)


class LiveComments:
    """Holds what is being done for each comment that is worked on now."""

    def __init__(self, moved: Callable[[], None]) -> None:
        """Start empty. `moved` is called after each change, and may not wait."""
        self._moved = moved
        self._held: dict[str, records.CommentWork] = {}

    def watch(self, comment_id: str, since: str) -> Observers:
        """Give what watches a turn of the comment's helper, which starts now.

        A helper may take several turns. The work began with its first.
        """
        if comment_id not in self._held:
            work = records.CommentWork(since=since, thinking=None, steps=())
            self._put(comment_id, work)

        def think(thinking: ModelThinking) -> None:
            held = self._held[comment_id]
            self._put(comment_id, replace(held, thinking=_as_sent(thinking)))

        async def tried(ended: ToolCallEnded) -> None:
            fits = not ended.result.is_error
            step: records.CommentStep = "wrote_change" if fits else "change_did_not_fit"
            held = self._held[comment_id]
            self._put(comment_id, replace(held, steps=(*held.steps, step)))

        return Observers(after_tool=(tried,), thinking=(think,))

    def ended(self, comment_id: str) -> None:
        """Nothing works on the comment now."""
        if self._held.pop(comment_id, None) is not None:
            self._moved()

    def now(self) -> Mapping[str, records.CommentWork]:
        """Give the work on each comment."""
        return dict(self._held)

    def _put(self, comment_id: str, work: records.CommentWork) -> None:
        self._held[comment_id] = work
        self._moved()


def _as_sent(thinking: ModelThinking) -> records.ThoughtSoFar:
    cut = len(thinking.text) > MOST_CHARS
    text = marked(thinking.text[-MOST_CHARS:], "model")
    return records.ThoughtSoFar(
        text=replace(text, cut=cut), since=thinking.since, until=thinking.until
    )
