"""The model of one chat: which was set last, and the ladder its runs then have."""

import asyncio
import dataclasses

import pytest

from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.core import NamedModel, Route
from lamplighter.core.event_types import CHAT_MODEL_SET, PRIVACY_CHANGED, READ_VERSION
from lamplighter.core.route_step import profiles
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.session_model import kept_ladder, model_now, with_chat_model
from lamplighter.ports import Failure, NewEvent, side_log_id
from lamplighter.ports.json_value import JsonObject, JsonValue
from tests.ladder_kit import FRONTIER, FRONTIER_PROFILE, LADDER, LOCAL, LOCAL_PROFILE
from tests.run_history import AT, PRICES

CHAT = "sess-chat"
HOSTED = "other-hosted"
HERE = "other-here"


def spec(*always: str, private: str | None = None) -> RunSpec:
    """Give settings with four models, whose main model and backups are `always`."""
    default = Route("default", "always", always)
    stays = () if private is None else (Route("private", "private", (private,)),)
    more = (
        NamedModel(HOSTED, FRONTIER_PROFILE, PRICES),
        NamedModel(HERE, LOCAL_PROFILE, PRICES),
    )
    models = (*LADDER.models, *more)
    return dataclasses.replace(LADDER, models=models, routes=(*stays, default))


def ladders(found: RunSpec) -> list[tuple[str, ...]]:
    return [route.models for route in found.routes]


def last_set(*payloads: JsonObject) -> str | None | Failure:
    log = InMemoryEventLog({}, 100_000)
    version = READ_VERSION[CHAT_MODEL_SET]
    events = [NewEvent(CHAT_MODEL_SET, version, each, AT) for each in payloads]
    # Another act of yours after them changes nothing about it.
    other = NewEvent(PRIVACY_CHANGED, READ_VERSION[PRIVACY_CHANGED], to("no"), AT)

    async def read() -> str | None | Failure:
        await log.append(side_log_id(CHAT), [*events, other], 0)
        return await model_now(CHAT, log)

    return asyncio.run(read())


def to(model: JsonValue, session: str = CHAT) -> JsonObject:
    return {"session": session, "to": model, "client": "Made-up Mac app"}


def test_a_kept_chat_whose_own_model_is_gone_starts_on_your_main_one_here() -> None:
    kept = spec(HERE, private=LOCAL)
    assert ladders(with_chat_model(kept, "gone")) == ladders(
        with_chat_model(kept, None)
    )
    assert ladders(with_chat_model(kept, "gone"))[0] == (HERE,)


def test_a_kept_run_may_call_its_own_model_or_the_route_kept_here() -> None:
    paid_main = spec(FRONTIER, HERE, private=LOCAL)
    known = profiles(paid_main)
    # Another model here is no help to it, although a paid run may move to it.
    assert kept_ladder(paid_main.routes, known, None) == (LOCAL,)
    assert kept_ladder(paid_main.routes, known, HERE) == (HERE,)
    assert kept_ladder(paid_main.routes, known, HOSTED) == (LOCAL,)
    main_here = spec(HERE, FRONTIER, LOCAL)
    assert kept_ladder(main_here.routes, known, None) == (HERE, LOCAL)


def test_the_model_set_last_is_the_chat_s() -> None:
    assert last_set() is None
    assert last_set(to("first"), to("second")) == "second"
    assert last_set(to("first"), to(None)) is None


def test_what_sets_no_model_of_this_chat_is_passed_over() -> None:
    assert last_set(to("first"), to("second", session="sess-other")) == "first"
    assert last_set(to("first"), to(7)) == "first"


def test_the_chat_s_model_takes_the_main_one_s_place_before_the_backup() -> None:
    settings = spec(FRONTIER, LOCAL, private=LOCAL)
    found = with_chat_model(settings, HOSTED)
    assert ladders(found) == [(LOCAL,), (HOSTED, LOCAL)]
    # Its places are not yours, so no run takes one for the other.
    assert found.routes[1].id != settings.routes[1].id
    assert found.routes[0] == settings.routes[0]


def test_a_model_on_this_mac_answers_the_chat_s_private_runs_too() -> None:
    found = with_chat_model(spec(FRONTIER, LOCAL, private=LOCAL), HERE)
    assert ladders(found) == [(HERE, LOCAL), (HERE, LOCAL)]
    found = with_chat_model(spec(LOCAL, FRONTIER, private=LOCAL), HERE)
    assert ladders(found) == [(HERE,), (HERE, FRONTIER)]


def test_the_backup_as_the_chat_s_model_has_no_backup() -> None:
    found = with_chat_model(spec(FRONTIER, LOCAL), LOCAL)
    assert ladders(found) == [(LOCAL,)]


@pytest.mark.parametrize("name", [None, "gone"])
def test_the_main_model_answers_with_none_set_or_one_that_is_gone(
    name: str | None,
) -> None:
    settings = spec(FRONTIER, LOCAL, private=LOCAL)
    assert with_chat_model(settings, name) == settings


def test_a_model_that_no_longer_takes_tool_calls_is_passed_over() -> None:
    talks = dataclasses.replace(LOCAL_PROFILE, tool_calls=False)
    settings = spec(FRONTIER)
    models = (*settings.models[:-1], NamedModel(HERE, talks, PRICES))
    settings = dataclasses.replace(settings, models=models)
    assert with_chat_model(settings, HERE) == settings
