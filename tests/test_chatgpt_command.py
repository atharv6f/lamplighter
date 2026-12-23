"""`lamplighter chatgpt`: the sign-in to your plan made and ended, one line for each."""

import asyncio
import io
import json
from pathlib import Path

import httpx
import pytest

import lamplighter.app.main as main_module
from lamplighter.adapters import FakeSecrets
from lamplighter.adapters.chatgpt import PlanSignInParts
from lamplighter.app.chatgpt_command import (
    PlanCommandParts,
    plan_sign_in,
    plan_sign_out,
)
from lamplighter.app.main import main
from lamplighter.ports import Failure, Secret
from tests.chatgpt.world import Browser, World, made_up_bytes, sign_in
from tests.settings_text import GOOD

LOCKED = Failure("needs_user", "none", "The Keychain is locked.", "SecretStore/made-up")


class Locked(FakeSecrets):
    """A Keychain that gives what it has, and takes and gives up nothing."""

    def put(self, name: str, value: Secret) -> None | Failure:
        return LOCKED

    def remove(self, name: str) -> None | Failure:
        return LOCKED


class Desk:
    """One run of the command, on a made-up OpenAI and Keychain."""

    def __init__(self, world: World) -> None:
        self.world = world
        self.browser = Browser(world.openai)
        self.out = io.StringIO()
        self.said: list[str] = []

    def sign_in(self) -> int:
        return asyncio.run(plan_sign_in(self._parts()))

    def sign_out(self) -> int:
        return asyncio.run(plan_sign_out(self._parts()))

    def line(self) -> dict[str, object]:
        """Give the one line it printed."""
        [line] = self.out.getvalue().splitlines()
        return json.loads(line)

    def _parts(self) -> PlanCommandParts:
        plan = self.world.plan()
        browser = PlanSignInParts(
            http=self.world.http(),
            entropy=made_up_bytes(),
            clock=self.world.clock,
            say=self.said.append,
            open_url=self.browser,
            keep_app=plan.keep_app,
        )
        return PlanCommandParts(plan, browser, self.out, self.said.append)


def test_a_sign_in_is_saved_and_no_token_is_printed(tmp_path: Path) -> None:
    desk = Desk(World(tmp_path))
    assert desk.sign_in() == 0
    assert desk.line() == {"ok": True}
    assert desk.world.saved().endswith("|made-up-access-1|made-up-refresh-1")
    assert "made-up-" not in desk.out.getvalue() + "".join(desk.said)


def test_a_sign_in_you_turn_down_says_so_and_saves_nothing(tmp_path: Path) -> None:
    desk = Desk(World(tmp_path))
    desk.browser.changes = {"code": None, "error": "access_denied"}
    assert desk.sign_in() == 1
    line = desk.line()
    assert (line["ok"], line["reason"]) == (False, "not_signed_in")
    assert desk.said[-1] == line["message"]
    assert "chatgpt" not in desk.world.store.saved


def test_a_locked_keychain_is_named_before_the_browser_opens(tmp_path: Path) -> None:
    world = World(tmp_path)

    class Unread(FakeSecrets):
        def get(self, name: str) -> Secret | Failure:
            return LOCKED

    world.store = Unread({})
    desk = Desk(world)
    assert desk.sign_in() == 1
    assert desk.line()["reason"] == "keychain_refused"
    assert desk.browser.opened == []


def test_a_sign_in_the_keychain_does_not_take_is_told_apart(tmp_path: Path) -> None:
    world = World(tmp_path, sign_in(0))

    class Full(FakeSecrets):
        def put(self, name: str, value: Secret) -> None | Failure:
            return LOCKED if name == "chatgpt" else super().put(name, value)

    full = Full({})
    full.saved |= world.store.saved
    world.store = full
    desk = Desk(world)
    assert desk.sign_in() == 1
    assert (desk.line()["reason"], desk.line()["message"]) == (
        "not_saved",
        "The Keychain is locked.",
    )


def test_a_sign_out_takes_it_out_and_tells_openai(tmp_path: Path) -> None:
    desk = Desk(World(tmp_path, sign_in(0)))
    assert desk.sign_out() == 0
    assert (desk.line(), desk.said) == ({"ok": True}, [])
    assert "chatgpt" not in desk.world.store.saved
    assert desk.world.openai.live == set()


def test_a_sign_out_openai_did_not_hear_of_says_what_is_left(tmp_path: Path) -> None:
    desk = Desk(World(tmp_path, sign_in(0)))
    desk.world.openai.away = True
    assert desk.sign_out() == 0
    [left] = desk.said
    assert "Disconnect it in ChatGPT's settings." in left
    assert "chatgpt" not in desk.world.store.saved


def test_a_sign_out_the_keychain_refuses_is_said_so(tmp_path: Path) -> None:
    world = World(tmp_path, sign_in(0))
    locked = Locked({})
    locked.saved |= world.store.saved
    world.store = locked
    desk = Desk(world)
    assert desk.sign_out() == 1
    assert desk.line()["reason"] == "keychain_refused"


def test_the_command_line_runs_each_of_the_two(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    world = World(tmp_path, sign_in(0))
    # The command reads the real clock.
    world.openai.claims = {"exp": 4_102_444_800}
    build = httpx.AsyncClient

    def client(trust_env: bool, follow_redirects: bool = False) -> httpx.AsyncClient:
        # Your shell's proxy settings must never carry a token, nor a redirect.
        assert not trust_env and not follow_redirects
        return build(transport=httpx.MockTransport(world.openai))

    monkeypatch.setattr(main_module.httpx, "AsyncClient", client)
    browser = Browser(world.openai)
    monkeypatch.setattr(main_module, "open_in_browser", browser)
    settings = tmp_path / "settings" / "lamplighter.toml"
    settings.parent.mkdir()
    settings.write_text(GOOD)
    command = ["--config", str(settings), "chatgpt"]
    assert main([*command, "sign-out"], world.store) == 0
    assert "chatgpt" not in world.store.saved
    assert main([*command, "sign-in"], world.store) == 0
    assert world.saved().endswith("|made-up-access-1|made-up-refresh-1")
    assert len(browser.opened) == 1
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [line["ok"] for line in lines] == [True, True]
