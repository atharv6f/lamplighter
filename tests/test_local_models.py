"""The models on this Mac that runs may call, and whether each can be used."""

import asyncio
from pathlib import Path

from lamplighter.app.local_models import (
    kept_models,
    local_in_use,
    not_fetched,
    told_names,
    without_file,
)
from lamplighter.app.model_settings import ServerPlace
from lamplighter.app.weights_source import WeightsSource
from lamplighter.core import Route
from lamplighter.ports import HealthCheck, ModelProfile
from tests.ladder_kit import DOWN, LOCAL_PROFILE, SteeredHealth
from tests.model_samples import PROFILE

ROUTES = (
    Route("private", "private", ("here",)),
    Route("default", "always", ("backup", "paid")),
)
PROFILES: dict[str, ModelProfile] = {
    "here": LOCAL_PROFILE,
    "backup": LOCAL_PROFILE,
    "unused": LOCAL_PROFILE,
    "paid": PROFILE,
}


def test_a_model_no_route_names_is_not_one_in_use() -> None:
    names = ("unused", "here", "backup")
    health: dict[str, HealthCheck] = {name: SteeredHealth() for name in names}
    assert list(local_in_use(ROUTES, PROFILES, health, frozenset)) == ["backup", "here"]


def test_a_kept_run_is_no_better_off_for_another_model_that_is_up() -> None:
    health = {"here": SteeredHealth(DOWN), "backup": SteeredHealth()}
    # A run that isn't kept may move from the paid model to the backup.
    routes = (ROUTES[0], Route("default", "always", ("paid", "backup")))
    here = kept_models(routes, PROFILES, health, frozenset, None)
    assert list(here) == ["here"]
    assert asyncio.run(here["here"].health()) == DOWN


def test_a_model_no_route_names_is_asked_for_the_job_that_is_set_to_it() -> None:
    health = {name: SteeredHealth() for name in ("here", "unused")}
    asked = kept_models(ROUTES, PROFILES, health, frozenset, "unused")
    assert next(iter(asked)) == "unused"


def test_a_model_on_its_way_is_not_down_and_one_that_is_gone_is() -> None:
    coming = [frozenset({LOCAL_PROFILE.model})]
    health = {"here": SteeredHealth(DOWN)}
    check = local_in_use(ROUTES, PROFILES, health, lambda: coming[0])["here"]
    assert asyncio.run(check.health()) is None
    assert check.on_its_way()
    coming[0] = frozenset({"another"})
    assert not check.on_its_way()
    assert asyncio.run(check.health()) == DOWN
    health["here"].answer = None
    assert asyncio.run(check.health()) is None


def test_a_model_is_not_fetched_until_its_weights_folder_is_there(
    tmp_path: Path,
) -> None:
    folder = "~/lamplighter-models/weights/made-up"
    source = WeightsSource("made-up/weights", "a" * 40, ("one.gguf",), folder)
    url = "http://127.0.0.1:8080"
    places = {
        "fetched": ServerPlace(url, "~/server", source),
        # These two say nothing of where their weights go.
        "server": ServerPlace(url, ""),
        "file": ServerPlace(url, "", file="~/made-up.gguf"),
    }
    assert not_fetched(places, tmp_path) == {"fetched"}
    (tmp_path / "lamplighter-models/weights/made-up").mkdir(parents=True)
    assert not_fetched(places, tmp_path) == frozenset()


def test_a_model_whose_file_was_deleted_has_none(tmp_path: Path) -> None:
    here, deleted, coming = (str(tmp_path / f"{n}.gguf") for n in ("a", "b", "c"))
    Path(here).write_bytes(b"made up")
    places = {
        "here": ServerPlace("", "", file=here),
        "deleted": ServerPlace("", "", file=deleted),
        "coming": ServerPlace("", "", file=coming),
        "server": ServerPlace("http://127.0.0.1:11434", ""),
    }
    assert without_file(places, {coming}) == {"deleted"}


def test_a_file_that_cannot_be_looked_at_is_not_taken_for_deleted(
    tmp_path: Path,
) -> None:
    # A file where a folder should be stands for a folder that cannot be read.
    (tmp_path / "folder").write_bytes(b"made up")
    file = str(tmp_path / "folder" / "a.gguf")
    assert without_file({"a": ServerPlace("", "", file=file)}, ()) == frozenset()


def test_two_models_are_told_apart_by_their_names() -> None:
    assert told_names(["here"]) == {"here": "Local model"}
    assert told_names(["a", "b"]) == {"a": "Local model a", "b": "Local model b"}
    assert told_names([]) == {}
