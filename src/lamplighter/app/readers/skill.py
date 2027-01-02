"""Reads what a skill is, from the versions that were put in use."""

from dataclasses import dataclass

from lamplighter.app.skill_draft import is_kept
from lamplighter.app.skill_header import SkillFile, read_skill_file
from lamplighter.app.skill_history import SkillHistory, read_skill_history
from lamplighter.core import Deleted, Thing
from lamplighter.ports import ConfigStore, Failure, RolloutLedger, ThingName


@dataclass(frozen=True)
class SkillReader:
    """Reads the skills in use, and those that once were."""

    configs: ConfigStore
    rollout: RolloutLedger

    async def __call__(self, name: ThingName) -> Thing | Deleted | None | Failure:
        """Give the skill, titled by its name."""
        rows = await self.rollout.rows()
        if isinstance(rows, Failure):
            return rows
        history = await read_skill_history(self.configs, rows)
        if isinstance(history, Failure):
            return history
        found = history.get(name.id)
        if found is None:
            return None
        text = found.current
        if text is None:
            return Deleted(name, kept_here=_was_kept(found))
        read = read_skill_file(text.text)
        outside = text.from_outside or (isinstance(read, SkillFile) and read.outside)
        kept_here = isinstance(read, SkillFile) and read.kept_here
        return Thing(name, name.id, kept_here, outside, text.rev)


def _was_kept(history: SkillHistory) -> bool:
    # Its last text says, as the newest of those it had once.
    return bool(history.earlier) and is_kept(history.earlier[0].text)
