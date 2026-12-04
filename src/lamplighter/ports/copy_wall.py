"""What a wall around one copy of a repository is made of, as plain values."""

from dataclasses import dataclass

from lamplighter.ports.workspace_rules import FrozenPath


@dataclass(frozen=True, slots=True)
class CopyWall:
    """The wall of one copy: its two folders, what stays as it is, and its marker.

    `work` is the copy and `scratch` its scratch folder. `frozen` are the
    paths the wall keeps as they are, and `marker` the file only this
    wall may read. The app turns it into an executor, so a workspace can
    run commands in a copy without knowing which wall is up.
    """

    work: str
    scratch: str
    frozen: tuple[FrozenPath, ...]
    marker: str
