"""A skill source with made-up skills and no network, for tests."""

from collections.abc import Mapping

from lamplighter.adapters.skill_folder import NO_SKILL, not_a_skill
from lamplighter.ports import Failure, SkillFolder


class FakeSkillSource:
    """Gives the folder held for a link. Satisfies SkillSource."""

    def __init__(
        self,
        held: Mapping[str, SkillFolder | Failure],
        otherwise: SkillFolder | Failure | None = None,
    ) -> None:
        """Hold what each link leads to. Any other leads to `otherwise`, or no skill."""
        self._held = held
        self._otherwise = otherwise or not_a_skill(NO_SKILL)

    async def read(self, link: str) -> SkillFolder | Failure:
        """Give what the link leads to."""
        return self._held.get(link, self._otherwise)
