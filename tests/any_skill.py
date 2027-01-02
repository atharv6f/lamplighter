"""A made-up check of skills, for job tools whose test is not about them."""


async def any_skill(name: str, kept_here: bool) -> str | None:
    """Say that a job can work by the skill, whatever its name."""
    del name, kept_here
    return None
