"""A saved thing you linked in a message, and what the message shows of it."""

from dataclasses import dataclass
from typing import Literal

# What a message can link so far.
type LinkedKind = Literal["chat", "fact", "artifact", "job"]
LINKED_KINDS: tuple[LinkedKind, ...] = ("chat", "fact", "artifact", "job")
# The most things one message links. Each is shown beside the others in one
# room, so more of them would each show too little to be of use.
MOST_MESSAGE_LINKS = 10


@dataclass(frozen=True, slots=True)
class SentLink:
    """A chat, a fact, an artifact or a job in a message, as it was when sent.

    `title` is a chat's name then, and `shown` the part of it the message
    shows, or a fact's words, or a job's name. An artifact is named only, and
    a tool reads it. They are saved with the message, so it reads the same in
    every later request. `outside` says that some of the thing came from
    outside this Mac. `sent_out` is the version of a thing kept on this Mac that
    you said to send to this session's model, and None when no such yes was
    needed.

    `at` is an artifact's version then, or the number of a chat's last event.
    The rest is for a chat only: `turns` is how many turns it had, and
    `full_from` the first of the newest turns that are shown, or None when no
    turn was left out.
    """

    kind: LinkedKind
    id: str
    title: str
    shown: str
    outside: bool
    at: int | None = None
    turns: int = 0
    full_from: int | None = None
    sent_out: str | None = None


@dataclass(frozen=True, slots=True)
class NewerTurns:
    """What a chat linked by an earlier message has gained since the model was told.

    `count` turns are new, the first of them numbered `first`. `at` is the
    number of the chat's last event when this was found.
    """

    chat: str
    count: int
    first: int
    at: int
