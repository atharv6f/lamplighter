"""The port that makes a Word file."""

from collections.abc import Mapping
from typing import Protocol

from lamplighter.ports.artifact_library import ArtifactAt
from lamplighter.ports.diagram_layout import LaidOutDiagram
from lamplighter.ports.failure import Failure


class DocumentWriter(Protocol):
    """Makes a Word file of a document.

    Callers can rely on this:

    - Every part is in the file, in its order, as what it is: a heading is
      Word's heading, a list its list, a table its table, and a chart is one
      that Word draws, with its numbers in it.
    - With tabs, each that holds a document starts on a page of its own under
      the tab's name. The other tabs are left out.
    - A diagram is Word's own shapes, each where `diagrams` has it under the
      id of its part. One that isn't in there gives a Failure of the kind
      `invalid_input`, and no file without it.
    - The file has the look's fonts, sizes and colors, as styles.
    - A text stays a text. A link is one only where the document has one, to
      a web page or a mail address, and nothing in the file is fetched when it
      is opened.
    - The same version of a document gives the same bytes. Nothing is written
      to the disk.
    - An expected failure is returned, and never raised.
    """

    async def write(
        self, at: ArtifactAt, diagrams: Mapping[str, LaidOutDiagram]
    ) -> bytes | Failure:
        """Give the bytes of the `.docx` file."""
        ...
