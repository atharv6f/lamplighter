"""The models on this Mac that the runs of a config may call, and whether each can."""

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from lamplighter.app.model_settings import ServerPlace
from lamplighter.core import Route
from lamplighter.ports import Failure, HealthCheck, ModelProfile

type Coming = Callable[[], frozenset[str]]


@dataclass(frozen=True, slots=True)
class HereOrComing:
    """The check of a model a run may wait for. Satisfies HealthCheck.

    It passes while the model is being downloaded too: a run that needs it
    waits, so nothing is down.
    """

    check: HealthCheck
    called: str
    coming: Coming

    def on_its_way(self) -> bool:
        """Say whether the model is being downloaded now."""
        return self.called in self.coming()

    async def health(self) -> Failure | None:
        """Give why no run can use the model, or None."""
        return None if self.on_its_way() else await self.check.health()


def local_in_use(
    routes: Sequence[Route],
    profiles: Mapping[str, ModelProfile],
    health: Mapping[str, HealthCheck],
    coming: Coming,
) -> dict[str, HereOrComing]:
    """Give the checks of the models on this Mac that a route names, by their names.

    One that your settings hold but no route names is left out: nothing
    calls it, so it may be off, or deleted.
    """
    named = {name for route in routes for name in route.models}
    return {
        name: HereOrComing(check, profiles[name].model, coming)
        for name, check in sorted(health.items())
        if name in named
    }


def not_fetched(places: Mapping[str, ServerPlace], home: Path) -> frozenset[str]:
    """Give the models whose settings say where their weights go, with none there.

    The settings a new Mac starts with name such a model. It answers nothing
    until you download it, so it is not down. `home` is the folder `~` names.
    """
    return frozenset(
        name
        for name, place in places.items()
        if place.weights is not None and not place.weights.kept_in(home).is_dir()
    )


def told_names(models: Collection[str]) -> dict[str, str]:
    """Give the name you are told of each model on this Mac, by its own."""
    if len(models) == 1:
        return dict.fromkeys(models, "Local model")
    return {name: f"Local model {name}" for name in models}
