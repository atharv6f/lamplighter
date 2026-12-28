"""Which versions of an artifact are told of."""

from datetime import UTC, datetime, timedelta

from lamplighter.core.artifact_history import built_on, history
from lamplighter.ports import ArtifactVersion, ByRun, ByYou, ChangedBy, utc_text

NOON = datetime(2026, 11, 26, 12, tzinfo=UTC)
YOU, RUN = ByYou("mac"), ByRun("s-lunch", "r-1")


def version(
    number: int,
    minutes: float,
    by: ChangedBy = YOU,
    back_to: int | None = None,
    undid: bool = False,
) -> ArtifactVersion:
    at = utc_text(NOON + timedelta(minutes=minutes))
    return ArtifactVersion(number, at, by, "", False, False, False, back_to, undid)


def told(*versions: ArtifactVersion) -> list[int]:
    """Give the versions told of, for versions given from the first to the newest."""
    return [each.version for each in history(versions[::-1])]


def test_what_you_type_in_one_sitting_is_told_once() -> None:
    typed = [version(n, n) for n in range(2, 8)]
    # From the newest back, each is told that is ten minutes or more before the last.
    later = [version(8, 17), version(9, 30)]
    assert told(version(1, 0), *typed, *later) == [9, 8, 7, 1]


def test_what_lamplighter_did_and_what_went_back_is_always_told() -> None:
    assert told(
        version(1, 0),
        version(2, 1),
        version(3, 2, RUN),
        version(4, 3, RUN),
        version(5, 4),
        version(6, 5, back_to=2),
        version(7, 6),
        version(8, 7, undid=True),
        version(9, 8),
    ) == [9, 8, 7, 6, 5, 4, 3, 2, 1]


def test_a_very_long_list_keeps_the_newest_and_the_first() -> None:
    every = [version(n, n, RUN) for n in range(1, 301)]
    assert told(*every) == [*range(300, 100, -1), 1]
    assert told(*every[:201]) == [*range(201, 0, -1)]


def test_an_artifact_that_is_gone_has_none() -> None:
    assert history(()) == ()


def test_going_back_leaves_out_what_was_saved_in_between() -> None:
    versions = [version(n, n) for n in range(1, 5)]
    assert built_on(versions[::-1]) == {1, 2, 3, 4}
    versions += [version(5, 5, back_to=2), version(6, 6)]
    assert built_on(versions[::-1]) == {1, 2, 5, 6}
    # Going back once more, to before the first time, brings them in again.
    versions += [version(7, 7, back_to=4)]
    assert built_on(versions[::-1]) == {1, 2, 3, 4, 7}
