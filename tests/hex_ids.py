"""A counting id source whose ids have the real ones' shape: 16 hex characters.

Telegram's adapter reads a press only when its question's id has that
shape, so a test that presses a button needs ids a real source could give.
"""


class HexIds:
    """Gives 0000000000000001, 0000000000000002 and so on. Satisfies IdSource.

    As with `CountingIds`, a test that builds a new process on the same
    stores passes the same source on, so no id is given twice.
    """

    def __init__(self) -> None:
        """Start the count at 1."""
        self.given = 0

    def new_id(self) -> str:
        """Give the next id in the count."""
        self.given += 1
        return f"{self.given:016x}"
