"""What broke in pages while they were used, for the chat that mends them.

The app tells it and a chat reads it with the page, most often a moment later.
It is kept only while the service runs: after a restart the page breaks again
or it doesn't.
"""

from collections import OrderedDict

from lamplighter.ports import PageFault

# A page in a loop breaks over and over, and the first few say what is wrong.
MOST_KEPT = 5
# Pages kept at once. The one that broke longest ago is let go.
MOST_PAGES = 50


# A page is an artifact, or one tab of it.
type _Page = tuple[str, str | None]
type _Broken = tuple[int, tuple[PageFault, ...]]


class PageBreaks:
    """What broke in each page's newest version that broke."""

    def __init__(self) -> None:
        """Start with nothing broken."""
        self._broken: OrderedDict[_Page, _Broken] = OrderedDict()

    def add(
        self, artifact_id: str, version: int, tab: str | None, fault: PageFault
    ) -> None:
        """Keep one fault of a version. The ones of an older version are let go."""
        page = (artifact_id, tab)
        kept_version, kept = self._broken.pop(page, (version, ()))
        if version > kept_version:
            kept_version, kept = version, ()
        if version == kept_version and fault not in kept:
            kept = (*kept, fault)[:MOST_KEPT]
        self._broken[page] = (kept_version, kept)
        if len(self._broken) > MOST_PAGES:
            self._broken.popitem(last=False)

    def of(
        self, artifact_id: str, version: int, tab: str | None
    ) -> tuple[PageFault, ...]:
        """Give what broke in this version of the page, the first fault first."""
        kept_version, kept = self._broken.get((artifact_id, tab), (0, ()))
        return kept if kept_version == version else ()
