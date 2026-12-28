"""Turns how much you want a model to think into what that model can be told.

You choose one of four words, and they mean the same for every model:

- `normal` is what the model's maker set, so nothing is sent for it;
- `quick` is the least the model can think, if that is below normal;
- `deep` is one step above normal;
- `max` is the most the model can think, if that is above deep.

A model has only the words its own steps leave room for.
"""

from collections.abc import Mapping, Sequence

from lamplighter.ports import Effort, ModelProfile
from lamplighter.ports.owner_records import Thinking

# Where a word goes when the model does not have it: the nearest one below.
# Below `quick` there is nothing, so it goes up.
_NEXT_BEST: Mapping[Thinking, Thinking] = {
    "max": "deep",
    "deep": "normal",
    "quick": "normal",
}


def thinking_words(profile: ModelProfile) -> tuple[Thinking, ...]:
    """Give the words this model has, from the least, or none when it has no choice."""
    steps = _steps(profile)
    words: tuple[Thinking, ...] = ("quick", "normal", "deep", "max")
    return tuple(word for word in words if word in steps) if len(steps) > 1 else ()


def thinking_used(profile: ModelProfile, wanted: Thinking) -> Thinking | None:
    """Give the word a call uses when you want `wanted`, or None with no choice."""
    words = thinking_words(profile)
    if not words:
        return None
    word = wanted
    while word not in words:
        word = _NEXT_BEST[word]
    return word


def effort_for(profile: ModelProfile, wanted: Thinking) -> Effort | None:
    """Give what the model is told, or None to leave it as its maker set it."""
    word = thinking_used(profile, wanted)
    return None if word is None else _steps(profile)[word]


def least_effort(profile: ModelProfile) -> Effort | None:
    """Give what tells the model to think as little as it can.

    A server on this Mac takes `none` for any model, and does nothing with it
    when the model has no such switch. Elsewhere a wrong setting is an error, so
    a model whose steps are not known is told nothing.
    """
    if profile.efforts:
        return profile.efforts[0]
    return "none" if profile.stays_on_mac else None


def _steps(profile: ModelProfile) -> Mapping[Thinking, Effort | None]:
    # What each word this model has is sent as. Normal is sent as nothing.
    steps: dict[Thinking, Effort | None] = {"normal": None}
    efforts, usual = profile.efforts, profile.usual_effort
    if usual is None:
        # Nobody says where normal is, so only the two ends are sure.
        if len(efforts) > 1:
            steps |= {"quick": _least_thought(efforts), "max": efforts[-1]}
        return steps
    at = efforts.index(usual)
    below, above = efforts[:at], efforts[at + 1 :]
    if below:
        steps["quick"] = _least_thought(below)
    if above:
        steps["deep"] = above[0]
    if len(above) > 1:
        steps["max"] = above[-1]
    return steps


def _least_thought(efforts: Sequence[Effort]) -> Effort:
    # No thinking at all is a last resort: only for a model with nothing else
    # to offer here.
    return efforts[1] if efforts[0] == "none" and len(efforts) > 1 else efforts[0]
