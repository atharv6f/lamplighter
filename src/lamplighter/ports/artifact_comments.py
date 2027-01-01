"""The port for the comments on the parts of artifacts, and their answers."""

from dataclasses import dataclass
from typing import Literal, Protocol

from lamplighter.ports.failure import Failure
from lamplighter.ports.read_gate import Asker
from lamplighter.ports.thing_change import ChangedBy

# `waiting`: you wrote, and it has no answer yet. `asks`: it needs yours.
# `done`: answered. `kept` and `undone`: what you pressed after that.
type CommentState = Literal["waiting", "asks", "done", "kept", "undone"]


@dataclass(frozen=True, slots=True)
class MarkedWords:
    """The words a comment is about, with a few on each side.

    They are kept, so the comment can be shown when its part is gone. `at` is
    set for one thing in a page, which has no parts of its own: where it stood
    in the page, as a CSS selector. Its words are then what it said, and may
    be empty.
    """

    before: str
    words: str
    after: str
    at: str | None = None


@dataclass(frozen=True, slots=True)
class CommentLine:
    """One line of a comment: what you wrote, an answer, a Keep or an Undo.

    `landed_in` is the version the line made, or None when it made none.
    """

    number: int
    at: str
    by: ChangedBy
    state: CommentState
    text: str
    landed_in: int | None


@dataclass(frozen=True, slots=True)
class NewComment:
    """A comment to save, with its first line, which waits for an answer.

    `part_id` is None for a comment on the whole artifact. `at_version` is
    the version you saw. `session_id` is the chat it is shown in, and
    `written_in_chat` is False for one written at the part itself, whose
    answer is read there.
    """

    comment_id: str
    artifact_id: str
    part_id: str | None
    at_version: int
    marked: MarkedWords | None
    session_id: str | None
    written_in_chat: bool
    text: str
    by: ChangedBy
    asker: Asker
    outside: bool


@dataclass(frozen=True, slots=True)
class NewCommentLine:
    """A line to add to a comment. `after` is the number of its last line now."""

    comment_id: str
    after: int
    state: CommentState
    text: str


@dataclass(frozen=True, slots=True)
class ArtifactComment:
    """One comment as it is saved, with its lines, oldest first."""

    comment_id: str
    artifact_id: str
    part_id: str | None
    at_version: int
    marked: MarkedWords | None
    session_id: str | None
    written_in_chat: bool
    lines: tuple[CommentLine, ...]


class ArtifactComments(Protocol):
    """Keeps the comments on artifacts. A comment is never lost with its chat.

    Callers can rely on this:
    - `add` of the same comment again writes nothing. Another one under a
      used id is `conflict` with `detail["check"]` `same_comment`, also when
      the comment that has it is one the asker may not know of, or was
      deleted.
    - No read gives a deleted comment until it is brought back. The act store
      deletes one, as `DeletedStore` says.
    - A comment names a part that was there at `at_version`. The part may
      have gone since.
    - `add_line` is `conflict` with `detail["check"]` `comment_moved` when
      the comment has a newer line than `after`, and writes nothing. The
      same line added again by the same writer gives None, also when others
      came after it. A line that goes
      with a change to the artifact is saved with it, by `ArtifactStore`.
    - Private and outside text mark the artifact as a save of it does.
    - To `run`, a comment on a private artifact is one that was never made.
    - A comment on a deleted artifact takes no line: `conflict` with
      `detail["check"]` `deleted`.
    - `on` gives an artifact's comments, oldest first. No read asks who
      reads: the gate does, before the call. A chat or a run a comment
      names goes through the gate by itself.
    - `waiting` gives them in the order their newest lines were written, so
      one you replied to comes after those you wrote before the reply.
    - `waiting` and `in_chat` leave out the comments of a deleted artifact,
      which are there again once it is brought back.
    - `mark` is a short text that differs once any comment got a line, was
      deleted or was brought back.
    - An expected failure is returned, never raised.
    """

    async def add(self, comment: NewComment) -> None | Failure:
        """Save a comment and its first line."""
        ...

    async def add_line(
        self, line: NewCommentLine, by: ChangedBy, asker: Asker, outside: bool
    ) -> None | Failure:
        """Add a line that changes nothing in the artifact."""
        ...

    async def on(self, artifact_id: str) -> tuple[ArtifactComment, ...] | Failure:
        """Give every comment on the artifact, oldest first."""
        ...

    async def get(self, comment_id: str) -> ArtifactComment | None | Failure:
        """Give one comment, or None when there is none."""
        ...

    async def waiting(self) -> tuple[ArtifactComment, ...] | Failure:
        """Give every comment whose newest line is `waiting`, on any artifact."""
        ...

    async def mark(self) -> str | Failure:
        """Give the mark of all comments together, as they are now."""
        ...

    async def in_chat(self, session_id: str) -> tuple[ArtifactComment, ...] | Failure:
        """Give every comment shown in this chat, oldest first."""
        ...
