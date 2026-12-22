"""Reads how long a provider asks its callers to wait before the next call."""

import re

_SECONDS = re.compile(r"\d+(\.\d+)?")


def retry_after_ms(header: str | None) -> int | None:
    """Give the wait in a `retry-after` header in milliseconds, or None.

    The header may also hold a date, which the model providers do not send.
    A value that is not a plain number of seconds is treated as no value.
    """
    if header is None or not _SECONDS.fullmatch(header):
        return None
    return round(float(header) * 1000)
