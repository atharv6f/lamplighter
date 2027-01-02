"""Says when a model writes the same text over and over and will not end by itself.

Two calls of a model on this Mac ran to the output limit this way, each for more than
three minutes: one wrote 246 characters 204 times, the other a much longer piece.
"""

# Rightful text repeats as well: a tracker of a hundred empty rows, a grid of zeros,
# cards with the same words. A call that is stopped is lost, so its one piece must fill
# more than half of the room the reply has left. Words come to three or four characters
# a token, so two a token are that. Text with fewer, such as bare zeros, runs to the
# limit as before. Five hundred rows that are all alike can be stopped wrongly, and the
# model is then told to send them in several calls.
_FILLED_PER_TOKEN = 2
# A reply with little room left is near its limit anyway. This much is never stopped.
_LEAST_FILLED = 12_000
_ROUNDS = 3
# The end of the text, looked for further up.
_PROBE = 200
# The text is looked at each time it has grown by this much. To look at every piece
# of a few letters would cost more than the model's own writing. It is no round number,
# so that looks don't all fall on the same place of a piece with a round length.
_LOOKS_EVERY = 997


class RepeatWatch:
    """Watches one growing text."""

    def __init__(self, room: int) -> None:
        """Start with an empty text. `room` is how many tokens it may still come to."""
        self._filled = max(_LEAST_FILLED, room * _FILLED_PER_TOKEN)
        self._next_look = self._filled

    def sees_no_end(self, text: str) -> bool:
        """Say whether the text so far ends in one piece repeated too often."""
        if len(text) < self._next_look:
            return False
        self._next_look = len(text) + _LOOKS_EVERY
        return ends_in_repeats(text, self._filled)


def ends_in_repeats(text: str, filled: int) -> bool:
    """Say whether one piece, again and again unchanged, fills the end of a text."""
    probe = text[-_PROBE:]
    # From the last letter but one, so a piece of a single letter is found too.
    at = text.rfind(probe, 0, len(text) - 1)
    if at < 0:
        return False
    length = len(text) - _PROBE - at
    filled = max(filled, _ROUNDS * length)
    if len(text) < filled:
        return False
    return text[-filled:-length] == text[len(text) - filled + length :]
