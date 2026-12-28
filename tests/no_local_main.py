"""A main model that is not on this Mac, for a test of messages that come in."""


async def starts_elsewhere(model: str | None) -> bool:
    """Say that no run starts on a model on this Mac."""
    del model
    return False
