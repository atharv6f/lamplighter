"""The browser's part of a ChatGPT sign-in, and what of its answer is taken."""

import asyncio
import base64
import hashlib
from pathlib import Path
from typing import Any

import httpx
import pytest

from lamplighter.adapters.chatgpt import PlanSignInParts, chatgpt_sign_in
from lamplighter.adapters.chatgpt.saved import App, PlanSignIn
from lamplighter.ports import Failure
from tests.chatgpt.world import (
    AUTHORIZE,
    CLIENT,
    HOST,
    SCOPES,
    TOKENS,
    Browser,
    World,
    made_up_bytes,
)

NEW = App(HOST, None)
KNOWN = App(HOST, CLIENT)


class Run:
    """One sign-in in a made-up browser, and what it kept and said."""

    def __init__(self, folder: Path) -> None:
        self.world = World(folder)
        self.browser = Browser(self.world.openai)
        self.kept: list[App] = []
        self.unsaved: Failure | None = None
        self.said: list[str] = []

    async def keep(self, app: App) -> Failure | None:
        self.kept.append(app)
        return self.unsaved

    def run(self, app: App = NEW) -> PlanSignIn | Failure:
        async def scenario() -> PlanSignIn | Failure:
            async with self.world.http() as http:
                parts = PlanSignInParts(
                    http=http,
                    entropy=made_up_bytes(),
                    clock=self.world.clock,
                    say=self.said.append,
                    open_url=self.browser,
                    keep_app=self.keep,
                )
                return await chatgpt_sign_in(app, parts)

        return asyncio.run(scenario())


def failed(run: Run, app: App = NEW) -> Failure:
    why = run.run(app)
    assert isinstance(why, Failure), why
    assert "made-up-code" not in repr(why)
    return why


def test_the_first_sign_in_registers_the_app_and_gives_the_tokens(
    tmp_path: Path,
) -> None:
    run = Run(tmp_path)
    found = run.run()
    assert isinstance(found, PlanSignIn) and found.access is not None
    assert found.access.reveal() == "made-up-access-1"
    assert found.refresh.reveal() == "made-up-refresh-1"
    assert (found.runs_out - run.world.clock.now()).total_seconds() == 3_600
    assert run.kept == [KNOWN]
    [asked], [address] = run.browser.opened, run.browser.addresses
    assert address.startswith(f"{AUTHORIZE}?") and address == run.said[1]
    [form] = run.world.openai.forms
    proof = hashlib.sha256(form["code_verifier"].encode()).digest()
    assert asked == {
        "response_type": "code",
        "client_id": "dynamic_agent_client",
        "agent_name_hint": "Lamplighter",
        "ext_agent_host_id": HOST,
        "redirect_uri": asked["redirect_uri"],
        "scope": SCOPES,
        "resource": "https://api.openai.com/v1",
        "state": asked["state"],
        "nonce": asked["nonce"],
        "code_challenge": base64.urlsafe_b64encode(proof).rstrip(b"=").decode(),
        "code_challenge_method": "S256",
    }
    assert asked["redirect_uri"].startswith("http://127.0.0.1:")
    assert asked["redirect_uri"].endswith("/auth/callback")
    assert len({asked["state"], asked["nonce"], form["code_verifier"]}) == 3
    assert form == {
        "grant_type": "authorization_code",
        "client_id": CLIENT,
        "code": "made-up-code",
        "code_verifier": form["code_verifier"],
        "redirect_uri": asked["redirect_uri"],
        "resource": "https://api.openai.com/v1",
    }


@pytest.mark.parametrize("named", [CLIENT, None])
def test_a_later_sign_in_uses_the_same_app_and_asks_you_again(
    tmp_path: Path, named: str | None
) -> None:
    run = Run(tmp_path)
    run.browser.changes = {"client_id": named}
    assert isinstance(run.run(KNOWN), PlanSignIn)
    [asked] = run.browser.opened
    assert (asked["client_id"], asked["prompt"]) == (CLIENT, "consent")
    assert "agent_name_hint" not in asked


@pytest.mark.parametrize(
    ("changes", "more", "app"),
    [
        ({"state": "another"}, "", NEW),
        ({"state": None}, "", NEW),
        ({}, "&code=second", NEW),
        ({"code": None}, "", NEW),
        ({"client_id": None}, "", NEW),
        ({"client_id": "dynamic_agent_client"}, "", NEW),
        ({"client_id": "not|an|id"}, "", NEW),
        ({"client_id": "oaiapp_of_another"}, "", KNOWN),
        ({"error": "access_denied", "code": None}, "", NEW),
    ],
    ids=[
        "another sign-in",
        "no state",
        "a value twice",
        "no code",
        "not registered",
        "the asking name",
        "a wrong id",
        "another app",
        "you said no",
    ],
)
def test_an_answer_that_does_not_hold_sends_no_code(
    tmp_path: Path, changes: dict[str, str | None], more: str, app: App
) -> None:
    run = Run(tmp_path)
    run.browser.changes, run.browser.more = changes, more
    failed(run, app)
    assert TOKENS not in run.world.openai.asked
    assert run.kept == []


@pytest.mark.parametrize(
    "claims",
    [
        {"iss": "https://elsewhere.invalid"},
        {"aud": "oaiapp_of_another"},
        {"aud": ["oaiapp_of_another"]},
        {"nonce": "another"},
        {"exp": 1},
        {"exp": None},
    ],
)
def test_tokens_of_another_sign_in_are_not_taken(
    tmp_path: Path, claims: dict[str, Any]
) -> None:
    run = Run(tmp_path)
    run.world.openai.claims = claims
    assert failed(run).kind == "denied"


def test_the_audience_may_be_a_list(tmp_path: Path) -> None:
    run = Run(tmp_path)
    run.world.openai.claims = {"aud": [CLIENT, "more"]}
    assert isinstance(run.run(), PlanSignIn)


@pytest.mark.parametrize("token", [None, "a.b", "a.!.c", "a.W10.c"])
def test_an_id_token_that_cannot_be_read_is_not_taken(
    tmp_path: Path, token: str | None
) -> None:
    run = Run(tmp_path)
    answer = {
        "access_token": "a",
        "refresh_token": "r",
        "expires_in": 60,
        "scope": SCOPES,
        "id_token": token,
    }
    run.world.openai.answers = [httpx.Response(200, json=answer)]
    assert failed(run).kind == "denied"


def test_a_plan_you_did_not_allow_is_said_and_the_app_is_kept(tmp_path: Path) -> None:
    run = Run(tmp_path)
    run.world.openai.scope = "openid profile email offline_access"
    why = failed(run)
    assert why.message == "ChatGPT didn't allow Lamplighter to use your plan."
    assert run.kept == [KNOWN]


@pytest.mark.parametrize(
    "error", ["invalid_grant", {"code": "invalid_grant", "message": "made up"}]
)
def test_a_code_that_is_turned_down_is_said_and_the_app_is_kept(
    tmp_path: Path, error: object
) -> None:
    run = Run(tmp_path)
    run.world.openai.answers = [httpx.Response(400, json={"error": error})]
    why = failed(run)
    assert why.kind == "needs_user"
    assert why.message == (
        "ChatGPT didn't accept the sign-in (invalid_grant). It needs a personal"
        " account with Plus or Pro."
    )
    assert run.kept == [KNOWN]


@pytest.mark.parametrize("error", [{"message": "made up"}, ["made up"], None])
def test_a_refusal_that_names_no_error_gives_its_status(
    tmp_path: Path, error: object
) -> None:
    run = Run(tmp_path)
    run.world.openai.answers = [httpx.Response(400, json={"error": error})]
    assert failed(run).message == "ChatGPT's sign-in did not work (400)."


def test_an_app_that_cannot_be_kept_stops_before_the_code_is_used(
    tmp_path: Path,
) -> None:
    run = Run(tmp_path)
    run.unsaved = Failure("needs_user", "none", "The Keychain is locked.", "made up")
    assert failed(run) == run.unsaved
    assert run.world.openai.asked == []


def test_no_answer_in_time_is_said(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("lamplighter.adapters.chatgpt.sign_in._WAIT_SECONDS", 0.02)
    run = Run(tmp_path)
    monkeypatch.setattr(Browser, "__call__", lambda self, url: None)  # type: ignore[misc]
    assert failed(run).message == "No answer came from ChatGPT in 5 minutes."
