"""Trying an action again after a short wait when it fails for a while."""

import time


class TemporaryError(Exception):
    """A failure that may pass if the action is tried again."""


def retry(action, attempts=3, base_delay=1.0, sleep=time.sleep):
    """Call `action` up to `attempts` times, and give what it returns.

    After a failed try that is not the last, wait `base_delay * 2 ** n`
    seconds, where n counts the failed tries before it from 0: so 1, then
    2, then 4 seconds by default. The last try's TemporaryError is raised.
    """
    for attempt in range(attempts):
        sleep(base_delay * 2**attempt)
        try:
            return action()
        except TemporaryError:
            if attempt == attempts - 1:
                raise
