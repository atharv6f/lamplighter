"""What the fake remote fetched, kept where the fake workspace reads it."""

from collections.abc import Mapping
from dataclasses import dataclass, field

from lamplighter.ports import PullHeads

# A save's files: each one's mode and bytes by its path.
type MadeUpFiles = Mapping[str, tuple[str, bytes]]


@dataclass(slots=True)
class MadeUpStage:
    """The pull requests fetched for each workspace, and the commits saved.

    The git remote and the git workspace share the stage repository: a
    review's copy is made only at the head fetched into it for that
    workspace, and a push makes its commit from a save kept in it. The
    two fakes share this in its place. `pulls` are by repository and
    workspace id, and `saves` are each save's files by its repository and
    commit.
    """

    pulls: dict[tuple[str, str], PullHeads] = field(
        default_factory=dict[tuple[str, str], PullHeads]
    )
    saves: dict[tuple[str, str], MadeUpFiles] = field(
        default_factory=dict[tuple[str, str], MadeUpFiles]
    )
