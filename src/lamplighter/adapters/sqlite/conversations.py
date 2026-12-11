"""The current session of each conversation, in the store's SQLite file."""

import sqlite3

from lamplighter.adapters.sqlite.transaction import read, write
from lamplighter.ports import Failure, check_conversation

_SOURCE = "Conversations/sqlite"


class SqliteConversations:
    """Keeps each pair's session in the store's conversations table.

    Satisfies Conversations. It shares the connection that `open_database`
    gave, and each call is one transaction, committed with the store's
    durable settings.
    """

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    async def current(self, channel: str, conversation: str) -> str | None | Failure:
        """Give the session that the conversation's messages now go to."""
        refused = check_conversation(channel, conversation, None, _SOURCE)
        if refused is not None:
            return refused

        def body(connection: sqlite3.Connection) -> str | None:
            row = connection.execute(
                "SELECT session_id FROM conversations"
                " WHERE channel = ? AND conversation = ?",
                (channel, conversation),
            ).fetchone()
            return None if row is None else row[0]

        return read(self._connection, _SOURCE, body)

    async def set_current(
        self, channel: str, conversation: str, session_id: str
    ) -> None | Failure:
        """Make a session the one that the conversation's messages go to."""
        refused = check_conversation(channel, conversation, session_id, _SOURCE)
        if refused is not None:
            return refused

        return write(
            self._connection,
            _SOURCE,
            lambda c: put_current(c, channel, conversation, session_id),
        )


def put_current(
    connection: sqlite3.Connection,
    channel: str,
    conversation: str,
    session_id: str | None,
) -> None:
    """Set the conversation's current session, or clear it for None.

    It runs inside a transaction the caller holds, with checked values.
    Every writer of this table in this package uses it.
    """
    if session_id is None:
        connection.execute(
            "DELETE FROM conversations WHERE channel = ? AND conversation = ?",
            (channel, conversation),
        )
        return
    connection.execute(
        "INSERT INTO conversations (channel, conversation, session_id)"
        " VALUES (?, ?, ?) ON CONFLICT (channel, conversation)"
        " DO UPDATE SET session_id = excluded.session_id",
        (channel, conversation, session_id),
    )
