"""The wire of the capability `skills`: when each skill was used."""

from lamplighter.app.link.own_parts import WireSources
from lamplighter.core.link import SkillUses


def wire_skill_uses(sources: WireSources) -> SkillUses:
    """Give the count of each skill's uses, in the service and the reader alike."""
    return SkillUses(sources.stores.log)
