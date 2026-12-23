"""How a model's window is shared between what it reads and its reply."""

# The smallest window a model can have here. Beside the reply's share, the
# front of the shipped settings fits in it twice, with some room for your own
# AGENTS.md and skills. A test fails once the front has outgrown it.
LEAST_WINDOW = 32_768
# What the shipped settings let one call ask for, whatever a model can give.
_MOST_ASKED = 16_000


def reply_share(window: int, offered: int) -> int:
    """Give the most output to set for a model that can give `offered` tokens.

    A small window keeps a quarter for the reply, since the rest is for what
    the model reads. A larger one has room for the most a call asks for.
    """
    if window >= 4 * _MOST_ASKED:
        return offered
    return min(offered, max(1, window // 4))
