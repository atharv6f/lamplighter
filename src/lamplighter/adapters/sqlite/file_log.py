"""Empties the store file's log, so that text deleted for good is not left in it."""

import sqlite3


def clear_log(connection: sqlite3.Connection) -> bool:
    """Fold the log back into the file and empty it. Say whether it was emptied.

    It does nothing while another process is reading or writing. The delete
    has already happened, so an error here only means the log waits for the
    next open, which clears it.
    """
    try:
        (busy, _, _) = connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    except sqlite3.Error:
        return False
    return busy == 0
