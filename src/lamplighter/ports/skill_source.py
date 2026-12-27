"""The port that reads a skill someone else wrote, from the link you pasted."""

from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.failure import Failure


@dataclass(frozen=True, slots=True)
class SourceFile:
    """One file of a skill's folder, by its path in it.

    `text` is None for a file that is no text a skill may have: a program, a
    picture, a link to another file, or a name that leads out of the folder.
    """

    path: str
    text: str | None


@dataclass(frozen=True, slots=True)
class SkillFolder:
    """A skill as it was found: where, and its files, `SKILL.md` among them.

    `came_from` is where it was read in the end, such as
    `github.com/owner/repo/skills/name`, with no query of the link. None of
    it has been judged: all of it is a stranger's text.
    """

    came_from: str
    files: tuple[SourceFile, ...]


class SkillSource(Protocol):
    """Reads what a link leads to. It runs nothing and keeps nothing.

    Callers can rely on this:

    - `read` gives the one skill at the link. Only a public address is ever
      connected to, over https, at each step of a redirect.
    - A link that leads to no skill, to several, or to one too large is
      `invalid_input`. A site that cannot be reached, or whose answer cannot
      be read, is `unavailable`, and one that asks for a slower pace is
      `throttled`. Each effect is `none`, and each message can be shown.
    """

    async def read(self, link: str) -> SkillFolder | Failure:
        """Read the skill at the link."""
        ...
