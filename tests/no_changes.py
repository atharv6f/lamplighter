"""A list of changes with nothing in it, for a link whose jobs were never changed."""

from lamplighter.ports import ThingChange, ThingName


class NoChanges:
    """Says of every thing that it was never changed. Satisfies ChangeStore."""

    async def of(self, thing: ThingName) -> tuple[ThingChange, ...]:
        """Give no change."""
        del thing
        return ()
