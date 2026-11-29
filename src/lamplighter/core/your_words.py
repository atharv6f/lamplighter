"""Which words of a session were yours as of a reply, and if that reply was tainted.

Pure. Both are read as of the reply that made a memory call, never for the
whole session: the model wrote a reply's calls before it saw the results
of that reply, so a page read by one call cannot steer another call of
the same reply.
"""

from collections.abc import Sequence

from lamplighter.core.memory_text import normal

# A shorter quote proves little: most short phrases are in most messages.
_FEWEST_QUOTE_CHARS = 8


def quote_found(
    quote: str | None, your_words: Sequence[tuple[int, str]], before_seq: int
) -> bool:
    """Say whether the quote is part of one of your messages saved before `before_seq`.

    `your_words` are the seq and the text of each of your messages, oldest
    first. Both sides are compared by the normal form, and the quote's
    must be at least 8 characters long.
    """
    if quote is None:
        return False
    wanted = normal(quote)
    if len(wanted) < _FEWEST_QUOTE_CHARS:
        return False
    return any(seq < before_seq and wanted in normal(text) for seq, text in your_words)


def tainted_at(tainted_from: int | None, reply_seq: int) -> bool:
    """Say whether a call of the reply at `reply_seq` came after the session's taint.

    `tainted_from` is the seq of the first event that tainted the session,
    or None when nothing has.
    """
    return tainted_from is not None and tainted_from < reply_seq
