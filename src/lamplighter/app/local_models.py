"""The models on this Mac that the runs of a config may call, and whether each can."""

from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from lamplighter.app.model_settings import ServerPlace
from lamplighter.core import Route
from lamplighter.core.session_model import kept_ladder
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
    return _checks_of(sorted(named), profiles, health, coming)


def kept_models(
    routes: Sequence[Route],
    profiles: Mapping[str, ModelProfile],
    health: Mapping[str, HealthCheck],
    coming: Coming,
    own_model: str | None,
) -> dict[str, HereOrComing]:
    """Give the checks of the models that a run kept on this Mac may call.

    Another model of this Mac that is up is of no use to it. `own_model` is
    the chat's or the job's own, or None for your main one.
    """
    names = kept_ladder(routes, profiles, own_model)
    return _checks_of(names, profiles, health, coming)


def _checks_of(
    names: Iterable[str],
    profiles: Mapping[str, ModelProfile],
    health: Mapping[str, HealthCheck],
    coming: Coming,
) -> dict[str, HereOrComing]:
    return {
        name: HereOrComing(health[name], profiles[name].model, coming)
        for name in names
        if name in health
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


def without_file(
    places: Mapping[str, ServerPlace], downloads: Collection[str]
) -> frozenset[str]:
    """Give the models Lamplighter runs from a file whose file is not there.

    You may delete one, and your settings still name it. `downloads` holds
    the paths of the files that are being downloaded or failed to be: those
    have a line of their own that says so.
    """
    return frozenset(
        name
        for name, place in places.items()
        if place.file and place.file not in downloads and _is_gone(place.file)
    )


def _is_gone(file: str) -> bool:
    try:
        Path(file).stat()
    except FileNotFoundError:
        return True
    except OSError:
        # One that cannot be looked at may still be there.
        return False
    return False


def told_names(models: Collection[str]) -> dict[str, str]:
    """Give the name you are told of each model on this Mac, by its own."""
    if len(models) == 1:
        return dict.fromkeys(models, "Local model")
    return {name: f"Local model {name}" for name in models}
