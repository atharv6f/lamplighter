"""The port that reads a document you sent to another app, as it is there now."""

from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.failure import Failure


@dataclass(frozen=True, slots=True)
class SentDocument:
    """A document as the other app has it.

    `word_file` is the whole of it as a Word file, and `changed_at` when it was
    last changed there. Others may have changed it, so its words are from outside.
    """

    word_file: bytes
    changed_at: str


class SentDocuments(Protocol):
    """Reads back the documents that this app put in another one.

    Callers can rely on this:

    - `read` only reads. It changes nothing there, so it may be made again.
    - The words of a Failure are for you, and say what to do. It is `needs_user`
      when the account must sign in again, `invalid_input` when the document is in
      the trash or gone, and `denied` when the other app doesn't let it be read.
      The others are worth trying again.
    - `document` is the other app's own id for it, as the answer of the send gave
      it. One that can be no such id is `invalid_input`, and is asked of nobody.
    """

    async def read(self, account: str, document: str) -> SentDocument | Failure:
        """Give the document with this id, in this account."""
        ...
