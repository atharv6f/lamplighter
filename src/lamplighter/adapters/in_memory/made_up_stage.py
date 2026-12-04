"""What the fake remote fetched, kept where the fake workspace reads it."""

from dataclasses import dataclass, field

from lamplighter.ports import PullHeads


@dataclass(slots=True)
class MadeUpStage:
    """The pull requests fetched for each workspace, by repository and id.

    The git remote and the git workspace share the stage repository: a
    review's copy is made only at the head fetched into it for that
    workspace. The two fakes share this in its place.
    """

    pulls: dict[tuple[str, str], PullHeads] = field(
        default_factory=dict[tuple[str, str], PullHeads]
    )
