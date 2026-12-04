"""A run's lines, their digest, and where two runs' lines first differ."""

from collections.abc import Iterator

from tests.sim.digest import digest, first_difference, line_of


class _BackwardSet(frozenset[str]):
    # A set whose order in memory is backward, as a hash seed may make it.

    def __iter__(self) -> Iterator[str]:
        return iter(sorted(super().__iter__(), reverse=True))


def test_a_set_is_written_sorted_whatever_its_order_in_memory() -> None:
    line = line_of("ticks", {"open": _BackwardSet({"job-a", "job-b", "job-c"})})
    assert line == 'ticks {"open":["job-a","job-b","job-c"]}'


def test_keys_are_sorted_and_text_written_as_itself() -> None:
    assert line_of("shown", {"text": "café", "kind": "reply"}) == (
        'shown {"kind":"reply","text":"café"}'
    )


def test_the_first_line_that_differs_is_named_with_both_runs() -> None:
    one = ["event a", "event b", "shown c"]
    other = ["event a", "event x", "shown y"]
    assert first_difference(one, other) == "line 2 differs:\nevent b\nevent x"


def test_a_run_with_more_lines_is_told_apart() -> None:
    report = first_difference(["event a"], ["event a", "event b"])
    assert report == "one run has 1 lines and the other 2: same to 1"


def test_the_digest_follows_the_order_of_the_lines() -> None:
    assert digest(["event a", "event b"]) != digest(["event b", "event a"])
    assert digest(["event a"]) == digest(["event a"])
