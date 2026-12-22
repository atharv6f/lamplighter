"""The wire of the models that other apps on this Mac offer."""

from lamplighter.app.app_models import AppModelsParts
from lamplighter.app.link.own_parts import WireSources


def wire_app_models(sources: WireSources) -> AppModelsParts | None:
    """Give what finds the models, in the service only: the reader asks no app."""
    if sources.service is None:
        return None
    return sources.built.find(AppModelsParts)
