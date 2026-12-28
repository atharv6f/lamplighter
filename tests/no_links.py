"""A store of links that has none, for a link whose tests file no chat."""

from lamplighter.ports import Failure, ThingLink, ThingName


class NoLinks:
    """Has no link. Satisfies LinkStore."""

    async def linked_to(self, thing: ThingName) -> tuple[ThingLink, ...] | Failure:
        """Give no link."""
        del thing
        return ()

    async def linked_from(self, thing: ThingName) -> tuple[ThingLink, ...] | Failure:
        """Give no link."""
        del thing
        return ()
