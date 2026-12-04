"""When two entries of a path are the same thing, as the plan of an undo sees it."""

import pytest

from lamplighter.ports import BlobHandle, Entry, entries_match, now_matches

HASH = "a" * 64
OTHER_HASH = "b" * 64
BLOB = BlobHandle("c" * 64, 3, "application/octet-stream")


@pytest.mark.parametrize(
    ("one", "other", "match"),
    [
        (None, None, True),
        (None, Entry("dir", mode=0o755), False),
        (Entry("dir", mode=0o755), Entry("dir", mode=0o755), True),
        (Entry("dir", mode=0o755), Entry("dir", mode=0o700), False),
        (
            Entry("file", mode=0o644, hash=HASH),
            Entry("file", mode=0o644, hash=HASH),
            True,
        ),
        (
            Entry("file", mode=0o644, hash=HASH),
            Entry("file", mode=0o600, hash=HASH),
            False,
        ),
        (
            Entry("file", mode=0o644, hash=HASH),
            Entry("file", mode=0o644, hash=OTHER_HASH),
            False,
        ),
        # A file tool's recipe has no mode, so the mode is not compared.
        (Entry("file", hash=HASH), Entry("file", mode=0o600, hash=HASH), True),
        # Where a copy is kept is not part of what the path is.
        (
            Entry("file", mode=0o644, hash=HASH, blob=BLOB),
            Entry("file", mode=0o644, hash=HASH),
            True,
        ),
        (Entry("link", to="a.txt"), Entry("link", to="a.txt"), True),
        (Entry("link", to="a.txt"), Entry("link", to="b.txt"), False),
        (Entry("file", mode=0o644, hash=HASH), Entry("dir", mode=0o644), False),
        (Entry("other"), Entry("other"), False),
    ],
)
def test_entries_match_as_the_rule_says(
    one: Entry | None, other: Entry | None, match: bool
) -> None:
    assert entries_match(one, other) is match
    assert entries_match(other, one) is match


def test_a_folder_with_the_owner_s_bits_added_is_still_its_side_now() -> None:
    side = Entry("dir", mode=0o055)
    assert now_matches(Entry("dir", mode=0o755), side)
    assert not now_matches(Entry("dir", mode=0o775), side)
    assert not entries_match(Entry("dir", mode=0o755), side)


def test_only_a_folder_is_matched_with_the_owner_s_bits() -> None:
    side = Entry("file", mode=0o044, hash=HASH)
    assert not now_matches(Entry("file", mode=0o744, hash=HASH), side)
    assert not now_matches(None, Entry("dir", mode=0o055))
