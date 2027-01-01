"""Says when a model writes the same text over and over and will not end by itself.

Two calls of a model on this Mac ran to the output limit this way, each for more than
three minutes: one wrote 246 characters 204 times, the other a much longer piece.
"""

# Rightful text repeats as well: rows of zeros, cells of a grid, cards with the same
# words. So a short piece must fill half of what a call has room for, and a longer
# one must come three times and fill a few screens.
_SHORT = 200
_MOST_OF_SHORT = 24_000
_MOST_OF_LONG = 6_000
_ROUNDS = 3
# The end of the text, looked for further up. Shorter than every long piece.
_PROBE = 200
# The text is looked at each time it has grown by this much. To look at every piece
# of a few letters would cost more than the model's own writing.
_LOOKS_EVERY = 1_000


class RepeatWatch:
    """Watches one growing text."""

    def __init__(self) -> None:
        """Start with an empty text."""
        self._next_look = _MOST_OF_LONG

    def sees_no_end(self, text: str) -> bool:
        """Say whether the text so far ends in one piece repeated too often."""
        if len(text) < self._next_look:
            return False
        self._next_look = len(text) + _LOOKS_EVERY
        return ends_in_repeats(text)


def ends_in_repeats(text: str) -> bool:
    """Say whether a text ends in one piece that comes again and again, unchanged."""
    probe = text[-_PROBE:]
    # From the last letter but one, so a piece of a single letter is found too.
    at = text.rfind(probe, 0, len(text) - 1)
    if at < 0:
        return False
    length = len(text) - _PROBE - at
    filled = _MOST_OF_SHORT if length < _SHORT else _MOST_OF_LONG
    filled = max(filled, _ROUNDS * length)
    if len(text) < filled:
        return False
    return text[-filled:-length] == text[len(text) - filled + length :]
