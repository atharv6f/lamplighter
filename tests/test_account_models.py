"""The models of the accounts you added: the list's, or the account's own."""

import asyncio
import dataclasses
import random
from collections.abc import AsyncGenerator, Sequence
from pathlib import Path

import pytest

from lamplighter.adapters import ScriptedModel
from lamplighter.adapters.scripted_model import ScriptedBreak, ScriptedReply
from lamplighter.app.account_models import PLAN, AccountModels, HostedClients
from lamplighter.app.accounts import Account
from lamplighter.app.model_catalog import CatalogModel, model_catalog
from lamplighter.app.model_keys import KeyChecks, ModelKeys, held_keys
from lamplighter.app.other_providers import other_providers
from lamplighter.ports import (
    Failure,
    ModelEvent,
    ModelProfile,
    ModelRequest,
    OfferedModel,
    Secret,
    TextPart,
    ToolCallPart,
)
from tests.account_kit import MadeUpAccount, no_client
from tests.chatgpt.world import World, sign_in

KEY = "made-up-key-0001"
OWN = Account(
    "at_models_example_com", "models.example.com", "https://models.example.com/v1"
)
DEEPSEEK = Account("deepseek", "DeepSeek", "https://api.deepseek.com")
CALL = ToolCallPart("call-1", "look_up_time", {"city": "Lisbon"})


class Desk:
    """One account added by its address, and what asks it."""

    def __init__(self, models: Sequence[OfferedModel] = (), good: str = KEY) -> None:
        self.account = MadeUpAccount(good, models)
        self.keys = held_keys(Secret(OWN.name, KEY), addresses={OWN.name: OWN.address})
        self.found = self.with_clients(HostedClients(no_client))

    def with_clients(self, clients: HostedClients) -> AccountModels:
        checks = KeyChecks({}, lambda account: self.account)
        return AccountModels(self.keys, checks, clients)

    def models(self) -> tuple[CatalogModel, ...]:
        return asyncio.run(self.found.models(OWN))


def test_an_account_is_listed_with_its_key_held_or_not() -> None:
    desk = Desk()
    desk.keys.addresses[DEEPSEEK.name] = DEEPSEEK.address
    assert desk.found.accounts() == [PLAN, OWN, DEEPSEEK]


def test_a_provider_on_the_list_is_not_asked_for_its_models() -> None:
    desk = Desk()
    models = asyncio.run(desk.found.models(DEEPSEEK))
    assert models == other_providers()["deepseek"].models()
    assert desk.account.asked == 0


def test_a_model_nobody_knows_is_given_modest_numbers_and_no_price() -> None:
    desk = Desk([OfferedModel("made-up-9", None), OfferedModel("made-up-8", 40_000)])
    assert desk.models() == (
        CatalogModel("made-up-9", "made-up-9", 32_768, 8_192, False, None),
        CatalogModel("made-up-8", "made-up-8", 40_000, 8_192, False, None),
    )


def test_a_model_the_list_knows_gets_its_name_and_numbers_but_no_price() -> None:
    known = model_catalog()[1].models[0]
    desk = Desk([OfferedModel(f"openai/{known.id}", None)])
    [model] = desk.models()
    assert (model.id, model.label) == (f"openai/{known.id}", known.label)
    assert (model.window, model.max_output) == (known.window, known.max_output)
    # One that this account runs with a smaller window writes less at once.
    [small] = Desk([OfferedModel(known.id, 40_000)]).models()
    assert (small.window, small.max_output) == (40_000, 10_000)
    # What the account asks for it may be another price.
    assert model.prices is None


def test_the_list_says_whether_a_model_sees_until_its_account_does() -> None:
    models = [model for one in model_catalog() for model in one.models]
    seeing = next(model.id for model in models if model.images)
    blind = next(model.id for model in models if not model.images)
    asked = [(seeing, None), (blind, None), (blind, True), ("made-up-9", None)]
    for name, said in asked:
        [model] = Desk([OfferedModel(name, None, images=said)]).models()
        assert model.images == (said or name == seeing), name


def test_a_model_nobody_knows_is_called_what_its_account_calls_it() -> None:
    desk = Desk([OfferedModel("made-up-9", None, "Made-up Nine")])
    assert [model.label for model in desk.models()] == ["Made-up Nine"]


def test_your_plan_is_asked_for_its_models_once_you_are_signed_in(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, sign_in(0))
    desk = Desk()
    desk.keys.plan = world.plan()
    assert asyncio.run(desk.found.models(PLAN)) == ()
    desk.keys[PLAN.name].put(world.held.get())
    models = asyncio.run(desk.found.models(PLAN))
    # The second says that it takes text alone.
    assert models == (
        CatalogModel("made-up-large", "Made-up Large", 32_768, 8_192, True, None),
        CatalogModel("made-up-small", "made-up-small", 32_768, 8_192, False, None),
    )
    assert desk.account.asked == 0


def test_a_name_that_moves_to_a_newer_model_is_left_out() -> None:
    desk = Desk([OfferedModel("made-up-latest", None), OfferedModel("made-up-9", None)])
    assert [model.id for model in desk.models()] == ["made-up-9"]


def test_an_account_is_asked_once_for_each_key() -> None:
    desk = Desk([OfferedModel("made-up-9", None)])
    assert desk.models() == desk.models()
    assert desk.account.asked == 1
    desk.keys[OWN.name].put(Secret(OWN.name, KEY))
    desk.models()
    assert desk.account.asked == 2


def test_an_account_that_does_not_say_is_asked_again() -> None:
    desk = Desk([OfferedModel("made-up-9", None)])
    desk.account.listed.away = True
    assert desk.models() == ()
    desk.account.listed.away = False
    assert len(desk.models()) == 1
    desk.keys[OWN.name].put(None)
    assert desk.models() == ()


def test_an_account_that_never_answers_holds_the_page_up_for_a_moment_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    desk = Desk([OfferedModel("made-up-9", None)])

    async def never(key: Secret) -> tuple[OfferedModel, ...] | Failure:
        await asyncio.Event().wait()
        raise AssertionError("nothing sets the event")

    monkeypatch.setattr(desk.account.listed, "offered", never)
    monkeypatch.setattr("lamplighter.app.account_models._WAIT_S", 0.01)
    assert desk.models() == ()


# A model nobody has listed is tried.


def tried(
    turn: ScriptedReply | ScriptedBreak, account: Account = OWN
) -> tuple[str | None, list[ModelProfile]]:
    built: list[ModelProfile] = []
    desk = Desk()

    def client(profile: ModelProfile, keys: ModelKeys) -> ScriptedModel:
        assert keys is desk.keys
        built.append(profile)
        return ScriptedModel(profile, [turn], random.Random(7))

    model = CatalogModel("made-up-9", "Made Up 9", 32_768, 8_192, False, None)
    found = desk.with_clients(HostedClients(client))
    return asyncio.run(found.tried(account, model)), built


def test_a_model_that_calls_the_tool_can_be_used() -> None:
    why, [profile] = tried(ScriptedReply((CALL,), "tool_calls"))
    assert why is None
    assert (profile.adapter, profile.model) == (OWN.name, "made-up-9")


@pytest.mark.parametrize(
    "part",
    [
        TextPart("It is noon."),
        dataclasses.replace(CALL, arguments=None, raw_arguments="{", parse_error="cut"),
    ],
    ids=["only text", "a call that cannot be read"],
)
def test_a_model_that_calls_no_tool_cannot(part: TextPart | ToolCallPart) -> None:
    assert tried(ScriptedReply((part,), "end"))[0] == "Made Up 9 can't use tools."


def test_a_model_with_too_small_a_window_is_not_tried() -> None:
    model = CatalogModel("made-up-9", "Made Up 9", 32_767, 8_191, False, None)
    why = asyncio.run(Desk().found.tried(OWN, model))
    assert why == "Made Up 9's context window is too small."


def test_a_try_that_fails_says_what_the_account_said() -> None:
    said = Failure("needs_user", "none", "You have no credit.", "Model/made-up")
    assert tried(ScriptedBreak((), said))[0] == said.message


def test_a_try_ends_before_the_app_stops_waiting() -> None:
    asked: list[ModelRequest] = []

    class Asked(ScriptedModel):
        def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
            asked.append(request)
            return super().stream(request)

    turn = ScriptedReply((CALL,), "tool_calls")
    desk = Desk()
    found = desk.with_clients(
        HostedClients(lambda profile, keys: Asked(profile, [turn], random.Random(7)))
    )
    model = CatalogModel("made-up-9", "Made Up 9", 32_768, 8_192, False, None)
    asyncio.run(found.tried(OWN, model))
    [request] = asked
    # The app gives up on any answer after 30 seconds.
    assert request.deadline_ms * (1 + request.retries) < 30_000


def test_a_model_of_the_list_is_not_tried() -> None:
    assert tried(ScriptedReply((), "end"), DEEPSEEK) == (None, [])
