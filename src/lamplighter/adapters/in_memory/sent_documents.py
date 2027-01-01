"""The documents in another app, for tests: made-up ones in memory."""

from lamplighter.ports import Failure, SentDocument


class InMemorySentDocuments:
    """Made-up accounts, each with its documents. Satisfies SentDocuments.

    A test puts a document in `held`, under its account and id, or None there for
    one in the trash. It sets `failure` to have every read fail.
    """

    def __init__(self) -> None:
        """Start with no document in any account."""
        self.held: dict[tuple[str, str], SentDocument | None] = {}
        self.failure: Failure | None = None

    async def read(self, account: str, document: str) -> SentDocument | Failure:
        """Give the document with this id, in this account."""
        if self.failure is not None:
            return self.failure
        found = self.held.get((account, document))
        if found is None:
            return Failure(
                "invalid_input", "none", "The document isn't there.", "InMemory"
            )
        return found
