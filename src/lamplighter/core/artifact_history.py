"""The versions of an artifact as you and a model are told of them."""

from collections.abc import Sequence
from datetime import datetime, timedelta

from lamplighter.ports import ArtifactVersion, ByYou

# What you type is saved at each pause, so a page you worked on for an hour has
# hundreds of versions. Those this close together are told as one.
_ONE_SITTING = timedelta(minutes=10)
# The most that are told, besides the first version.
_MOST_TOLD = 200


def history(versions: Sequence[ArtifactVersion]) -> tuple[ArtifactVersion, ...]:
    """Give the versions worth telling of, newest first, as `versions` are.

    Of the changes you made by hand within ten minutes the last is given. The
    newest version and the first are always there.
    """
    told: list[ArtifactVersion] = []
    for version in versions:
        if version.version == 1 or not told or not _is_same_sitting(version, told[-1]):
            told.append(version)
    if len(told) <= _MOST_TOLD:
        return tuple(told)
    return (*told[:_MOST_TOLD], told[-1])


def built_on(versions: Sequence[ArtifactVersion]) -> frozenset[int]:
    """Give the versions the newest one is built on, for all of them, newest first.

    What was saved between a version and the one it went back to is left out:
    nothing it did is in the artifact any more.
    """
    found: set[int] = set()
    newest_left: int | None = None
    for version in versions:
        if newest_left is not None and version.version > newest_left:
            continue
        found.add(version.version)
        newest_left = version.back_to
    return frozenset(found)


def _is_same_sitting(earlier: ArtifactVersion, told: ArtifactVersion) -> bool:
    if not (_is_typed(earlier) and _is_typed(told)):
        return False
    apart = datetime.fromisoformat(told.at) - datetime.fromisoformat(earlier.at)
    return apart < _ONE_SITTING


def _is_typed(version: ArtifactVersion) -> bool:
    # A version that put another one back is worth finding by itself.
    by_hand = isinstance(version.by, ByYou)
    return by_hand and version.back_to is None and not version.undid
