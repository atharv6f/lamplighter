"""A count with its noun, in the singular for one."""


def counted(count: int, noun: str) -> str:
    """Give the count and its noun, as "1 step" or "3 steps".

    The plural adds an "s", which is right for every noun the lines here use.
    """
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"
