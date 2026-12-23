"""The wire of the models that can be downloaded from Hugging Face."""

from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.model_downloads import ModelHub


def wire_model_hub(sources: WireSources) -> ModelHub | None:
    """Give what the calls work on, in the service only: the reader fetches nothing."""
    return None if sources.service is None else sources.built.find(ModelHub)
