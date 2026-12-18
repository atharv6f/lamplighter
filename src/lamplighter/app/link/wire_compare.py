"""The wire of comparing models: what a comparison runs on, given the service alone."""

from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.model_compare import CompareParts


def wire_compare(sources: WireSources) -> CompareParts | None:
    """Give what a comparison runs on, where the process was given it."""
    return sources.compare
