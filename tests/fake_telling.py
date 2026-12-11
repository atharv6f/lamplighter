"""A teller that keeps each notice it is asked to tell, for tests of its callers."""

from dataclasses import dataclass, field

from lamplighter.app.link import Told
from lamplighter.ports import Failure


@dataclass
class FakeTelling:
    """Keeps each ask, with the call that made it. Satisfies Telling.

    It saves nothing and keeps no episode: a test of a caller checks what
    the caller asked, and the teller's own tests check what it saves.
    """

    asked: list[tuple[str, Told]] = field(default_factory=lambda: [])
    failure: Failure | None = None

    async def tell(self, told: Told) -> Failure | None:
        """Keep a notice to tell."""
        self.asked.append(("tell", told))
        return self.failure

    async def began(self, told: Told) -> Failure | None:
        """Keep a state that began."""
        self.asked.append(("began", told))
        return self.failure

    async def ended(self, told: Told) -> Failure | None:
        """Keep a state that ended."""
        self.asked.append(("ended", told))
        return self.failure

    def texts(self) -> list[tuple[str, str]]:
        """Give each ask's call and text, in order."""
        return [(call, told.text) for call, told in self.asked]
