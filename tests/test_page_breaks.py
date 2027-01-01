"""What broke in pages, as it is kept for the chat that mends them."""

from lamplighter.core.page_breaks import MOST_KEPT, MOST_PAGES, PageBreaks
from lamplighter.ports import PageFault

LOG, OTHER = "a-00000000000a", "a-00000000000b"


def test_faults_are_kept_once_and_for_their_version_alone() -> None:
    breaks = PageBreaks()
    for line in (3, 3, 5):
        breaks.add(LOG, 2, None, PageFault("stopped", line))
    assert breaks.of(LOG, 2, None) == (PageFault("stopped", 3), PageFault("stopped", 5))
    assert breaks.of(LOG, 3, None) == breaks.of(OTHER, 2, None) == ()


def test_a_newer_version_starts_anew_and_an_older_one_adds_nothing() -> None:
    breaks = PageBreaks()
    breaks.add(LOG, 2, None, PageFault("stopped", 3))
    breaks.add(LOG, 4, None, PageFault("stopped", 8))
    breaks.add(LOG, 3, None, PageFault("stopped", 9))
    assert breaks.of(LOG, 4, None) == (PageFault("stopped", 8),)
    assert breaks.of(LOG, 2, None) == breaks.of(LOG, 3, None) == ()


def test_a_page_in_a_loop_and_many_pages_don_t_fill_the_memory() -> None:
    breaks = PageBreaks()
    for line in range(1, 100):
        breaks.add(LOG, 1, None, PageFault("stopped", line))
    assert len(breaks.of(LOG, 1, None)) == MOST_KEPT
    for number in range(MOST_PAGES):
        breaks.add(f"a-{number + 100:012x}", 1, None, PageFault("stopped"))
    assert breaks.of(LOG, 1, None) == ()
