"""The port that makes a Word file."""

from typing import Protocol

from lamplighter.ports.artifact_library import ArtifactAt
from lamplighter.ports.failure import Failure


class DocumentWriter(Protocol):
    """Makes a Word file of a document.

    Callers can rely on this:

    - Every part is in the file, in its order, as what it is: a heading is
      Word's heading, a list its list, a table its table, and a chart is one
      that Word draws, with its numbers in it.
    - The file has the look's fonts, sizes and colors, as styles.
    - A text stays a text. A link is one only where the document has one, to
      a web page or a mail address, and nothing in the file is fetched when it
      is opened.
    - The same version of a document gives the same bytes. Nothing is written
      to the disk.
    - An expected failure is returned, and never raised.
    """

    async def write(self, at: ArtifactAt) -> bytes | Failure:
        """Give the bytes of the `.docx` file."""
        ...
