"""The wire of the capability `skill_adding`: what reads a link, and what was read."""

from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.link.skill_adding import FoundSkills, LinkReader


def wire_skill_adding(sources: WireSources) -> FoundSkills | None:
    """Give the part in the service alone, since a skill is added to what runs."""
    links = sources.built.find(LinkReader)
    if sources.service is None or links is None:
        return None
    return FoundSkills(links.source)
