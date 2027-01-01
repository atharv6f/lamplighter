"""The layout of slides as the app measures it, in a page off the screen."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from lamplighter.adapters.slides.measured import layout_of
from lamplighter.ports import Failure, LaidOutSlides


@dataclass(frozen=True)
class AppSlidesLayout:
    """Lays slides out in the app.

    `measured` waits for the JSON the app sends for one version of an
    artifact, or gives why there is none.
    """

    measured: Callable[[str, int, str | None], Awaitable[str | Failure]]

    async def lay_out(
        self, artifact_id: str, version: int, tab: str | None
    ) -> LaidOutSlides | Failure:
        """Give where everything is on every slide."""
        found = await self.measured(artifact_id, version, tab)
        return found if isinstance(found, Failure) else layout_of(found)
