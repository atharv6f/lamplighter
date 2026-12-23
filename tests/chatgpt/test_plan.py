"""The sign-in to a ChatGPT plan is renewed in time, once, and never lost."""

import asyncio
from collections.abc import Awaitable
from datetime import timedelta
from pathlib import Path

import httpx
import pytest

from lamplighter.adapters import FakeSecrets, SystemClock
from lamplighter.adapters.chatgpt import ChatGptPlan, tokens_in
from lamplighter.adapters.chatgpt.saved import PlanSignIn, as_item, from_item
from lamplighter.ports import Failure, OfferedModel, Secret
from tests.chatgpt.world import CLIENT, MODELS, REVOKE, TOKENS, World, sign_in
from tests.fake_clock import START


def ran[T](work: Awaitable[T]) -> T:
    async def scenario() -> T:
        return await work

    return asyncio.run(scenario())


def access_of(plan: ChatGptPlan) -> str:
    token = plan.access()
    assert token is not None
    return token.reveal()


def test_a_token_with_time_left_is_used_as_it_is(tmp_path: Path) -> None:
    world = World(tmp_path, sign_in(0, minutes=2))
    plan = world.plan()
    assert ran(plan.ready()) is None
    assert (access_of(plan), world.openai.asked) == ("made-up-access-0", [])
    assert world.told == ["made-up-refresh-0", "made-up-access-0"]


def test_a_token_about_to_run_out_is_renewed_and_saved(tmp_path: Path) -> None:
    world = World(tmp_path, sign_in(0, minutes=1))
    plan = world.plan()
    assert ran(plan.ready()) is None
    assert access_of(plan) == "made-up-access-1"
    assert world.openai.forms == [
        {
            "grant_type": "refresh_token",
            "client_id": CLIENT,
            "refresh_token": "made-up-refresh-0",
            "resource": "https://api.openai.com/v1",
        }
    ]
    assert world.saved() == as_item(sign_in(1)).reveal()
    assert {"made-up-refresh-1", "made-up-access-1"} <= set(world.told)


def test_many_calls_at_once_renew_it_once(tmp_path: Path) -> None:
    # The real clock, since the made-up one never waits for the other process.
    world = World(tmp_path, sign_in(0, minutes=0), clock=SystemClock())
    plan, other = world.plan(), world.plan()

    async def scenario() -> list[Failure | None]:
        asks = [plan.ready(), plan.ready(), other.ready(), other.ready()]
        return await asyncio.gather(*asks)

    assert asyncio.run(scenario()) == [None] * 4
    assert world.openai.asked == [TOKENS]


def test_a_renewal_by_another_process_is_taken_up(tmp_path: Path) -> None:
    world = World(tmp_path, sign_in(0, minutes=0))
    world.store.put("chatgpt", as_item(sign_in(5)))
    plan = world.plan()
    assert ran(plan.ready()) is None
    assert (access_of(plan), world.openai.asked) == ("made-up-access-5", [])


def test_a_sign_in_that_ended_needs_you(tmp_path: Path) -> None:
    world = World(tmp_path, sign_in(0, minutes=0))
    world.openai.live.clear()
    plan = world.plan()
    why = ran(plan.ready())
    assert isinstance(why, Failure) and why.kind == "needs_user"
    assert why.message == (
        "Your ChatGPT sign-in has ended. Sign in again in Settings > Models."
    )
    # It is held no longer, so the app can say that you are signed out.
    assert world.held.get() is None


def test_a_sign_in_you_took_out_elsewhere_is_held_no_longer(tmp_path: Path) -> None:
    world = World(tmp_path, sign_in(0, minutes=0))
    world.store.remove("chatgpt")
    why = ran(world.plan().ready())
    assert isinstance(why, Failure)
    assert why.message == "You're not signed in to ChatGPT."
    assert world.held.get() is None


def test_a_locked_keychain_leaves_the_sign_in_held(tmp_path: Path) -> None:
    world = World(tmp_path, sign_in(0, minutes=0))
    locked = Failure("needs_user", "none", "The Keychain is locked.", "made up")

    class Locked(FakeSecrets):
        def get(self, name: str) -> Secret | Failure:
            return locked

    assert ran(world.plan(Locked({})).ready()) == locked
    assert world.held.get() is not None


@pytest.mark.parametrize(
    ("answer", "kind"),
    [
        (httpx.Response(500, json={"error": "invalid_grant?"}), "unavailable"),
        (httpx.Response(429), "throttled"),
        (httpx.Response(400, json={"error": "invalid_client"}), "unavailable"),
        (httpx.Response(200, json={"access_token": "a"}), "unavailable"),
        (httpx.Response(400, json={"error": {"code": "token_expired"}}), "needs_user"),
    ],
    ids=["a fault", "too many", "the client", "half an answer", "OpenAI's own form"],
)
def test_any_other_answer_leaves_the_sign_in_as_it_was(
    tmp_path: Path, answer: httpx.Response, kind: str
) -> None:
    world = World(tmp_path, sign_in(0, minutes=0))
    before = world.saved()
    world.openai.answers = [answer]
    plan = world.plan()
    why = ran(plan.ready())
    assert isinstance(why, Failure) and why.kind == kind
    assert "made-up-refresh-0" not in repr(why)
    assert world.saved() == before
    assert (world.held.get() is None) == (kind == "needs_user")


def test_no_sign_in_needs_you(tmp_path: Path) -> None:
    why = ran(World(tmp_path).plan().ready())
    assert isinstance(why, Failure)
    assert (why.kind, why.message) == ("needs_user", "You're not signed in to ChatGPT.")


def test_a_token_refused_early_is_renewed_at_the_next_call(tmp_path: Path) -> None:
    world = World(tmp_path, sign_in(0))
    plan = world.plan()
    plan.refuse()
    assert ran(plan.ready()) is None
    assert access_of(plan) == "made-up-access-1"


def test_a_stop_during_a_renewal_still_saves_it(tmp_path: Path) -> None:
    world = World(tmp_path, sign_in(0, minutes=0))

    async def scenario() -> None:
        world.openai.gate = asyncio.Event()
        asked = asyncio.create_task(world.plan().ready())
        while not world.openai.asked:
            await asyncio.sleep(0.001)
        asked.cancel()
        await asyncio.sleep(0)
        world.openai.gate.set()
        with pytest.raises(asyncio.CancelledError):
            await asked

    asyncio.run(scenario())
    assert world.saved() == as_item(sign_in(1)).reveal()


def test_tokens_the_keychain_did_not_take_are_used_and_saved_later(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = World(tmp_path, sign_in(0, minutes=0))
    plan = world.plan()
    put = world.store.put
    locked = Failure("needs_user", "none", "The Keychain is locked.", "made up")
    monkeypatch.setattr(world.store, "put", lambda name, value: locked)  # type: ignore[misc]

    async def scenario() -> None:
        assert await plan.ready() is None
        assert access_of(plan) == "made-up-access-1"
        assert "made-up-refresh-0" in world.saved()
        monkeypatch.setattr(world.store, "put", put)
        assert await plan.ready() is None

    asyncio.run(scenario())
    assert world.saved() == as_item(sign_in(1)).reveal()
    assert world.openai.asked == [TOKENS]


def test_a_new_sign_in_stands_over_tokens_that_were_not_saved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = World(tmp_path, sign_in(0, minutes=0))
    plan = world.plan()
    put = world.store.put
    locked = Failure("needs_user", "none", "The Keychain is locked.", "made up")

    async def scenario() -> None:
        monkeypatch.setattr(world.store, "put", lambda name, value: locked)  # type: ignore[misc]
        await plan.ready()
        monkeypatch.setattr(world.store, "put", put)
        put("chatgpt", as_item(sign_in(7)))
        await plan.ready()

    asyncio.run(scenario())
    assert access_of(plan) == "made-up-access-7"
    assert world.saved() == as_item(sign_in(7)).reveal()


def test_the_models_are_those_chatgpt_lists_each_once(tmp_path: Path) -> None:
    world = World(tmp_path, sign_in(0))
    [item] = [world.held.get()]
    assert item is not None
    assert ran(world.plan().offered(item)) == (
        OfferedModel("made-up-large", None, "Made-up Large", True),
        OfferedModel("made-up-small", None, None, False),
    )
    assert world.openai.asked == [MODELS]


def test_a_check_right_after_a_sign_in_ends_with_what_the_keychain_has(
    tmp_path: Path,
) -> None:
    # The service checks what it read, reads again, and is done once both
    # are the same.
    world = World(tmp_path, sign_in(0, minutes=0))
    plan = world.plan()
    first = world.held.get()
    assert first is not None
    assert ran(plan.check(first)) is None
    again = world.store.get("chatgpt")
    assert isinstance(again, Secret)
    assert again.reveal() != first.reveal()
    assert ran(plan.check(again)) is None
    assert world.openai.asked.count(TOKENS) == 1


def test_a_slow_renewal_is_not_waited_for_and_not_lost(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("lamplighter.adapters.chatgpt.plan._ASK_SECONDS", 0.05)
    world = World(tmp_path, sign_in(0, minutes=0))

    async def scenario() -> None:
        world.openai.gate = asyncio.Event()
        item = world.held.get()
        assert item is not None
        why = await world.plan().check(item)
        assert why is not None and why.kind == "unavailable"
        world.openai.gate.set()
        while "made-up-refresh-1" not in world.saved():
            await asyncio.sleep(0.001)

    asyncio.run(scenario())


def test_signing_out_ends_it_there_and_here_and_keeps_the_app(tmp_path: Path) -> None:
    world = World(tmp_path, sign_in(0))
    assert ran(world.plan().sign_out()) is None
    assert world.openai.forms == [
        {
            "token": "made-up-refresh-0",
            "token_type_hint": "refresh_token",
            "client_id": CLIENT,
        }
    ]
    assert world.openai.asked[-1] == REVOKE
    assert set(world.store.saved) == {"chatgpt_app"}


@pytest.mark.parametrize("where", ["https://elsewhere.invalid/revoke", None])
def test_a_sign_out_openai_did_not_hear_of_says_so(
    tmp_path: Path, where: str | None
) -> None:
    world = World(tmp_path, sign_in(0))
    world.openai.revoke_at = where
    left = ran(world.plan().sign_out())
    assert isinstance(left, str) and "Disconnect it in ChatGPT's settings" in left
    assert world.openai.forms == []
    assert "chatgpt" not in world.store.saved


def test_a_sign_out_with_no_sign_in_is_done(tmp_path: Path) -> None:
    world = World(tmp_path)
    assert ran(world.plan().sign_out()) is None
    assert world.openai.asked == []


def test_a_token_too_long_for_the_keychain_is_used_and_left_out(tmp_path: Path) -> None:
    world = World(tmp_path, sign_in(0, minutes=0))
    long = "a" * 5_000
    answer = {"access_token": long, "refresh_token": "made-up-r", "expires_in": 60_000}
    world.openai.answers = [httpx.Response(200, json=answer)]
    world.openai.taken.add(long)
    plan = world.plan()
    item = world.held.get()
    assert item is not None
    assert not isinstance(ran(plan.offered(item)), Failure)
    assert world.saved() == "0||made-up-r"
    assert ran(plan.ready()) is None
    assert access_of(plan) == long
    # Read again from the Keychain, as after a sign-in.
    again = world.store.get("chatgpt")
    assert isinstance(again, Secret)
    assert ran(plan.check(again)) is None
    assert world.openai.asked.count(TOKENS) == 1


@pytest.mark.parametrize("text", ["", "one", "1|a", "x|a|b", "1|a|"])
def test_a_value_that_is_no_sign_in_holds_no_token(text: str) -> None:
    assert from_item(Secret("chatgpt", text)) is None
    assert tokens_in(Secret("chatgpt", text)) == ()


def test_a_refresh_token_may_hold_the_mark_between_the_words() -> None:
    odd = PlanSignIn(Secret("r", "a|b"), None, START.replace(microsecond=0))
    back = from_item(as_item(odd))
    assert back is not None and back.access is None
    assert back.refresh.reveal() == "a|b"
    assert back.runs_out == odd.runs_out + timedelta(0)
