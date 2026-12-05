"""What the `first-reply` session sends, drawn from its seed: 60 messages over 6 chats.

Each message is a made-up question of 5 to 30 words that the local model
can answer in text without a tool, so every run gives a reply whose first
piece of text can be timed.
"""

import random
from dataclasses import dataclass

from scripts.trial.socket_client import Line

CHATS = 6
PER_CHAT = 10
FEWEST_WORDS = 5
MOST_WORDS = 30
# Made-up questions over the whole range of lengths, from 5 words to 30.
ASKS = (
    "Name one colour, nothing else.",
    "What is {n} plus 12? Answer with the number.",
    "Say in one short sentence what a lighthouse keeper does.",
    "Give me two words that rhyme with the number {n}, and say nothing else at all.",
    "In one sentence, why might a small boat stay in the harbour when the wind "
    "is strong?",
    "Write a two line poem about a lamp that is left on all night in an empty "
    "room by the sea.",
    "I am planning a walk of {n} kilometres tomorrow morning. In two sentences, "
    "what should I pack, and how early should I leave to finish before noon?",
    "Pretend you are a shopkeeper in a town near the coast. In two short "
    "sentences, greet a customer who has come in out of the rain and offer "
    "them something.",
)


@dataclass(frozen=True, slots=True)
class FirstReplyPlan:
    """The session's messages: one tuple of lines for each chat, in order."""

    seed: int
    chats: tuple[tuple[Line, ...], ...]


def draw_first_reply(seed: int, stamp: str) -> FirstReplyPlan:
    """Draw the plan of `seed`.

    `stamp` names the session's run, such as its UTC start, so a message's
    id is new in the store whichever seed a run before it used.
    """
    drawn = random.Random(seed)
    chats = tuple(
        tuple(
            Line(
                f"first-reply-{stamp}-{chat}-{n}",
                drawn.choice(ASKS).format(n=drawn.randint(2, 99)),
            )
            for n in range(PER_CHAT)
        )
        for chat in range(CHATS)
    )
    return FirstReplyPlan(seed, chats)
