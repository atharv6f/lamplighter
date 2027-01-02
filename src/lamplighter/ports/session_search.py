"""The port that finds words in the saved sessions: their names and their messages."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

from lamplighter.ports.failure import Failure

# Who wrote a text a search found: you, a text from outside you passed on,
# the model's reply, or a line of the harness's own.
type FoundSource = Literal["you", "outside", "model", "harness"]


@dataclass(frozen=True, slots=True)
class FoundName:
    """A session whose name holds every word, and when that name was given."""

    session_id: str
    name: str
    at: str
    kept_here: bool


@dataclass(frozen=True, slots=True)
class FoundText:
    """A message or a reply that holds every word.

    `event_id` is the id of the event that saved it, which is its item's id.
    `kept_here` says that its session is kept on this Mac now. `once_kept` says
    that it is, or that any run of it was: your yes to send the chat to another
    model is for that chat alone, so every other one goes on without it.
    `may_hold_outside` says that it may hold text you did not type: it was
    not your own message, or it is a reply, or a ready answer you
    pressed, in a chat that had read text from outside before. `replaced`
    says that you changed a message since, so that its chat no longer goes on from it.
    """

    session_id: str
    event_id: str
    at: str
    text: str
    source: FoundSource
    kept_here: bool
    once_kept: bool
    may_hold_outside: bool
    replaced: bool = False


@dataclass(frozen=True, slots=True)
class FoundInRun:
    """A text found in a run of a job, and the job."""

    job_id: str
    text: FoundText


class SessionSearch(Protocol):
    """Finds words in what the sessions saved. It saves nothing.

    Callers can rely on this:
    - `words` are already folded to one case, as `str.casefold` folds them,
      and none is empty. A text holds a word when its folded form holds it,
      so a word matches whatever its case, in any script.
    - A hit holds every word. Each list is newest first, by its place in
      the log, and holds at most `limit` hits.
    - `names` reads each session's name now: the newest `session_named` in
      its side log that names it. A name taken away is no name.
    - `texts` reads your messages and the replies, as their events saved
      them, with what only a model is told.
    - A session is kept here when a run of it was since you last sent it to a
      model elsewhere, or when its old Private switch was turned on since.
    - What marks a session as having read outside text marks a text too: the
      event that saved it, or, for one that is not your message, any event
      of its session before it.
    - A text is replaced when a later message of its session replaces it, or
      one before it.
    - `chats` gives one text of each chat, its newest that holds every word.
      A run of a job is no chat. `runs` does the same for each job that is
      saved now, over the sessions of its runs. Both look in and give a text as
      its chat shows it to you: a reply without its footer, a job's brief
      without the line over it, and no message the harness wrote for the model.
    - Nothing deleted is found. That covers what a deleted thing leaves behind:
      the runs of a deleted job. A helper's session outlives its chat too, so no
      helper's words are found at all.
    - An expected failure is returned, never raised.
    """

    async def names(
        self, words: Sequence[str], limit: int
    ) -> tuple[FoundName, ...] | Failure:
        """Give the sessions whose name holds every word, newest name first."""
        ...

    async def texts(
        self, words: Sequence[str], limit: int
    ) -> tuple[FoundText, ...] | Failure:
        """Give the messages and replies that hold every word, newest first."""
        ...

    async def open_texts(
        self, words: Sequence[str], limit: int
    ) -> tuple[FoundText, ...] | Failure:
        """Give as `texts` does, with those that are `once_kept` left out first.

        So however many of them there are, they take no place of another.
        """
        ...

    async def chats(
        self, words: Sequence[str], limit: int
    ) -> tuple[FoundText, ...] | Failure:
        """Give the newest text that holds every word in each chat, newest first."""
        ...

    async def runs(
        self, words: Sequence[str], limit: int
    ) -> tuple[FoundInRun, ...] | Failure:
        """Give the newest text that holds every word in each job's runs."""
        ...
