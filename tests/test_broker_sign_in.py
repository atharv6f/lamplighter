"""A browser sign-in against a made-up service and a scripted browser."""

import asyncio
import base64
import hashlib
import json
import socket
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta
from typing import Any
from urllib.parse import parse_qs, parse_qsl, urlencode, urlsplit

import httpx
import pytest

from lamplighter.adapters.broker import sign_in as sign_in_module
from lamplighter.adapters.broker.item import KnownClient, OAuthItem
from lamplighter.adapters.broker.sign_in import SignInParts, oauth_sign_in
from lamplighter.ports import Failure, HttpServer, OAuthSignIn, Secret, utc_text
from tests.broker_world import CLIENT_SECRET, SIGN_IN, URL, oauth_item
from tests.fake_clock import START, FakeClock

HTTP = HttpServer("http", URL)
ISSUER = SIGN_IN.issuer
CODE = "made-up-code"
OLD = KnownClient("made-up-client-old", None)
DYNAMIC = replace(
    SIGN_IN,
    client="dynamic",
    client_secret=False,
    registration_endpoint="https://auth.example.invalid/register",
    revocation_endpoint="https://auth.example.invalid/revoke",
    redirect_port=0,
)
# The browser's answer to the listener, from the values of the address it
# opened: values to encode, or a query written out as it is.
type Answer = Callable[[dict[str, str]], dict[str, str] | str]


class Service:
    """The made-up issuer, its server's metadata, and its token endpoint.

    A test changes `issuer_metadata`, `resource_metadata`, `exchange`,
    `refused_clients` or the places each document is served at to make one
    step answer otherwise. A place of None serves nothing there.
    """

    def __init__(self) -> None:
        self.issuer_metadata: dict[str, Any] = {
            "issuer": ISSUER,
            "authorization_endpoint": SIGN_IN.authorization_endpoint,
            "token_endpoint": SIGN_IN.token_endpoint,
            "code_challenge_methods_supported": ["S256"],
        }
        self.resource_metadata: dict[str, Any] = {"authorization_servers": [ISSUER]}
        self.exchange: dict[str, Any] = {
            "access_token": "made-up-access-1",
            "refresh_token": "made-up-refresh-1",
            "expires_in": 3_600,
            "token_type": "Bearer",
        }
        self.refused_clients: set[str] = set()
        self.issuer_place: str | None = "oauth-authorization-server"
        self.resource_place: str | None = "/mcp"
        self.registration: httpx.Response | None = None
        self.unreachable = False
        self.fetched: list[str] = []
        self.forms: list[dict[str, str]] = []
        self.registered: list[dict[str, Any]] = []

    async def __call__(self, sent: httpx.Request) -> httpx.Response:
        url = str(sent.url)
        self.fetched.append(url)
        if self.unreachable:
            raise httpx.ConnectError("made-up: no route")
        if url == f"{ISSUER}/.well-known/{self.issuer_place}":
            return httpx.Response(200, json=self.issuer_metadata)
        resource = "https://mcp.example.invalid/.well-known/oauth-protected-resource"
        if self.resource_place is not None and url == resource + self.resource_place:
            return httpx.Response(200, json=self.resource_metadata)
        if url == DYNAMIC.registration_endpoint:
            asked = json.loads(sent.content)
            self.registered.append(asked)
            if self.registration is not None:
                return self.registration
            return httpx.Response(
                201, json={"client_id": f"made-up-client-{len(self.registered)}"}
            )
        if url == SIGN_IN.token_endpoint:
            form = {k: v[0] for k, v in parse_qs(sent.content.decode()).items()}
            self.forms.append(form)
            if form["client_id"] in self.refused_clients:
                return httpx.Response(401, json={"error": "invalid_client"})
            return httpx.Response(200, json=self.exchange)
        return httpx.Response(404)


class Browser:
    """Opens each address it is given, and answers the listener as the service would.

    `answer` builds the callback's values from the address's own; a test
    changes it to answer otherwise, or sets it to None to never answer.
    """

    def __init__(self) -> None:
        self.opened: list[str] = []
        self.answer: Answer | None = lambda asked: {
            "code": CODE,
            "state": asked["state"],
            "iss": ISSUER,
        }
        self._tasks: list[asyncio.Task[None]] = []

    def __call__(self, url: str) -> None:
        self.opened.append(url)
        asked = dict(parse_qsl(urlsplit(url).query))
        if self.answer is not None:
            values = self.answer(asked)
            self._tasks.append(asyncio.ensure_future(_called_back(asked, values)))


async def _called_back(asked: dict[str, str], values: dict[str, str] | str) -> None:
    redirect = urlsplit(asked["redirect_uri"])
    query = urlencode(values) if isinstance(values, dict) else values
    reader, writer = await asyncio.open_connection(redirect.hostname, redirect.port)
    writer.write(f"GET {redirect.path}?{query} HTTP/1.1\r\n\r\n".encode())
    await writer.drain()
    await reader.read()
    writer.close()


class Run:
    """One sign-in's parts, and what it said and asked."""

    def __init__(self, sign_in: OAuthSignIn = SIGN_IN) -> None:
        self.sign_in = sign_in
        self.service = Service()
        self.browser = Browser()
        self.said: list[str] = []
        self.typed: list[bool] = []
        self.client: tuple[str, Secret | None] | None = None
        self.draws = 0

    def entropy(self, size: int) -> bytes:
        """Give made-up bytes, other ones at each call."""
        self.draws += 1
        return bytes((self.draws + place) % 256 for place in range(size))

    def typed_client(self, with_secret: bool) -> tuple[str, Secret | None]:
        self.typed.append(with_secret)
        if self.client is not None:
            return self.client
        secret = Secret("connector_notes_client_secret", CLIENT_SECRET)
        return "made-up-client", secret if with_secret else None

    def run(
        self, known: KnownClient | None = None, ask_anew: bool = False
    ) -> OAuthItem | Failure:
        async def scenario() -> OAuthItem | Failure:
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(self.service)
            ) as http:
                parts = SignInParts(
                    http=http,
                    entropy=self.entropy,
                    clock=FakeClock(),
                    say=self.said.append,
                    open_url=self.browser,
                    typed_client=self.typed_client,
                )
                return await oauth_sign_in(
                    "notes", HTTP, self.sign_in, known, ask_anew, parts
                )

        return asyncio.run(scenario())

    def asked(self, number: int = 0) -> dict[str, str]:
        return dict(parse_qsl(urlsplit(self.browser.opened[number]).query))


def test_a_sign_in_gives_the_new_item_bound_to_the_file(tmp_path: Any) -> None:
    run = Run()
    item = run.run()
    assert isinstance(item, OAuthItem), item
    assert item.client_id == "made-up-client"
    assert item.client_secret is not None
    assert item.client_secret.reveal() == CLIENT_SECRET
    assert item.refresh_token.reveal() == "made-up-refresh-1"
    assert item.access_token is not None
    assert item.access_token.reveal() == "made-up-access-1"
    assert item.bound == oauth_item().bound
    assert item.scopes == SIGN_IN.scopes
    assert run.typed == [True]


def test_the_address_opened_is_the_pinned_endpoint_with_pkce(tmp_path: Any) -> None:
    run = Run(replace(SIGN_IN, extra_authorization={"prompt": "consent"}))
    run.run()
    opened = urlsplit(run.browser.opened[0])
    assert f"{opened.scheme}://{opened.netloc}{opened.path}" == (
        SIGN_IN.authorization_endpoint
    )
    asked = run.asked()
    assert asked["response_type"] == "code"
    assert asked["client_id"] == "made-up-client"
    assert asked["scope"] == "notes.read notes.write"
    assert asked["code_challenge_method"] == "S256"
    assert asked["resource"] == SIGN_IN.resource
    assert asked["prompt"] == "consent"
    assert asked["redirect_uri"].startswith("http://127.0.0.1:")
    assert run.said[1] == run.browser.opened[0]
    form = run.service.forms[0]
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(form["code_verifier"].encode()).digest()
    )
    assert challenge.rstrip(b"=").decode() == asked["code_challenge"]
    assert form == {
        "grant_type": "authorization_code",
        "code": CODE,
        "redirect_uri": asked["redirect_uri"],
        "code_verifier": form["code_verifier"],
        "client_id": "made-up-client",
        "resource": SIGN_IN.resource,
        "client_secret": CLIENT_SECRET,
    }
    assert 43 <= len(form["code_verifier"]) <= 128
    assert asked["state"] != form["code_verifier"]


@pytest.mark.parametrize(
    "change",
    [
        {"issuer": "https://elsewhere.invalid"},
        {"authorization_endpoint": "https://elsewhere.invalid/authorize"},
        {"token_endpoint": "https://elsewhere.invalid/token"},
        {"code_challenge_methods_supported": ["plain"]},
        {"code_challenge_methods_supported": None},
    ],
    ids=["issuer", "authorization", "token", "no S256", "no methods"],
)
def test_issuer_metadata_that_differs_stops_before_the_browser(
    change: dict[str, Any],
) -> None:
    run = Run()
    run.service.issuer_metadata = {**run.service.issuer_metadata, **change}
    got = run.run()
    assert isinstance(got, Failure) and got.kind == "denied"
    assert got.message.endswith("Nothing was signed in.")
    assert run.browser.opened == [] and run.service.forms == []


def test_a_change_of_a_pinned_value_shows_both_values() -> None:
    run = Run()
    run.service.issuer_metadata["token_endpoint"] = "https://elsewhere.invalid/\x1b[2J"
    got = run.run()
    assert isinstance(got, Failure)
    assert got.message == (
        'notes\'s issuer gives token_endpoint "https://elsewhere.invalid/\\u001b[2J",'
        f' and your file pins "{SIGN_IN.token_endpoint}". Nothing was signed in.'
    )


@pytest.mark.parametrize(
    ("listed", "works"),
    [
        ([ISSUER], True),
        ([ISSUER + "/"], True),
        (["https://elsewhere.invalid", ISSUER], True),
        ([ISSUER + "//"], False),
        (["https://elsewhere.invalid"], False),
        ([], False),
        (ISSUER, False),
    ],
)
def test_the_server_must_name_the_pinned_issuer(listed: Any, works: bool) -> None:
    run = Run()
    run.service.resource_metadata = {"authorization_servers": listed}
    got = run.run()
    assert isinstance(got, OAuthItem) == works, got
    if not works:
        assert run.browser.opened == []


NOT_THIS_SIGN_IN: list[Answer] = [
    lambda asked: {"code": CODE, "state": "made-up-other-state", "iss": ISSUER},
    lambda asked: {"code": CODE, "iss": ISSUER},
    lambda asked: {
        "code": CODE,
        "state": asked["state"],
        "iss": "https://x.invalid",
    },
    lambda asked: f"code={CODE}&code=again&state={asked['state']}",
    lambda asked: {"state": asked["state"], "iss": ISSUER},
    lambda asked: {"code": "", "state": asked["state"], "iss": ISSUER},
    lambda asked: {"code": CODE, "state": "caf\u00e9", "iss": ISSUER},
    lambda asked: {"code": CODE, "state": asked["state"][:-1] + "x", "iss": ISSUER},
    lambda asked: {
        "error": "access_denied",
        "state": asked["state"],
        "iss": "https://x.invalid",
    },
]


@pytest.mark.parametrize(
    "answer",
    NOT_THIS_SIGN_IN,
    ids=[
        "another state",
        "no state",
        "another issuer",
        "a code twice",
        "no code",
        "empty",
        "a state not ascii",
        "a state that differs at its end",
        "an error from another issuer",
    ],
)
def test_an_answer_that_is_not_this_sign_in_s_is_refused(answer: Answer) -> None:
    run = Run()
    run.browser.answer = answer
    got = run.run()
    assert isinstance(got, Failure) and got.kind == "denied", got
    assert run.service.forms == []
    assert CODE not in got.message


def test_an_issuer_that_names_itself_must_name_itself_in_the_answer() -> None:
    run = Run()
    run.service.issuer_metadata["authorization_response_iss_parameter_supported"] = True
    run.browser.answer = lambda asked: {"code": CODE, "state": asked["state"]}
    got = run.run()
    assert isinstance(got, Failure)
    assert got.message == "The answer for notes did not name its issuer."
    plain = Run()
    plain.browser.answer = run.browser.answer
    assert isinstance(plain.run(), OAuthItem)
    # An error answer is held to the same rule, so it is never shown.
    erred = Run()
    erred.service.issuer_metadata["authorization_response_iss_parameter_supported"] = (
        True
    )
    erred.browser.answer = lambda asked: {"error": "x", "state": asked["state"]}
    got = erred.run()
    assert isinstance(got, Failure) and got.kind == "denied"
    assert got.message == "The answer for notes did not name its issuer."


@pytest.mark.parametrize(
    ("error", "named"), [("access_denied", "access_denied"), ("Bad\x1b", "an error")]
)
def test_an_error_from_the_page_shows_its_code_only(error: str, named: str) -> None:
    run = Run()
    run.browser.answer = lambda asked: {"error": error, "state": asked["state"]}
    got = run.run()
    assert isinstance(got, Failure) and got.kind == "needs_user"
    assert got.message == f"The sign-in page of notes answered {named}."


def test_an_answer_with_no_refresh_token_is_refused() -> None:
    run = Run()
    del run.service.exchange["refresh_token"]
    got = run.run()
    assert isinstance(got, Failure)
    assert got.message == (
        "notes gave no refresh token, so jobs could not use it. Check the client's"
        " settings and sign in again."
    )


def port_is_free(port: int) -> bool:
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def test_no_answer_in_time_says_so_and_closes_the_listener(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sign_in_module, "_WAIT_SECONDS", 0.05)
    port = fixed_port()
    run = Run(replace(SIGN_IN, redirect_port=port))
    run.browser.answer = None
    started = time.monotonic()
    got = run.run()
    assert time.monotonic() - started < 5
    assert isinstance(got, Failure)
    assert got.message == (
        "No answer came back for notes in 5 minutes. If the page said you're blocked,"
        " that account isn't the one the key was made with. Sign in with that one, or"
        " make a key for this one."
    )
    assert port_is_free(port)


def test_no_answer_for_a_reused_client_says_how_to_get_a_new_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sign_in_module, "_WAIT_SECONDS", 0.05)
    run = Run(replace(DYNAMIC, redirect_port=fixed_port()))
    run.browser.answer = None
    got = run.run(OLD)
    assert isinstance(got, Failure)
    assert got.message.endswith(
        "If the page showed an error about the app, sign out of notes and sign in"
        " again."
    )


def test_a_refresh_token_s_own_life_is_kept() -> None:
    run = Run()
    run.service.exchange["refresh_token_expires_in"] = 86_400
    item = run.run()
    assert isinstance(item, OAuthItem)
    assert item.refresh_expires_at == utc_text(START + timedelta(days=1))


def test_a_dynamic_client_is_registered_at_the_listener_s_real_address() -> None:
    run = Run(DYNAMIC)
    item = run.run()
    assert isinstance(item, OAuthItem) and item.client_id == "made-up-client-1"
    assert item.client_secret is None
    assert run.service.registered == [
        {
            "client_name": "Lamplighter",
            "redirect_uris": [run.asked()["redirect_uri"]],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
            "application_type": "native",
        }
    ]
    assert run.typed == []


def fixed_port() -> int:
    import socket

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_a_dynamic_client_on_a_fixed_port_is_used_again() -> None:
    run = Run(replace(DYNAMIC, redirect_port=fixed_port()))
    item = run.run(OLD)
    assert isinstance(item, OAuthItem) and item.client_id == "made-up-client-old"
    assert run.service.registered == []


@pytest.mark.parametrize(
    ("port", "ask_anew"),
    [(0, False), (None, True)],
    ids=["a free port", "asked for a new one"],
)
def test_otherwise_a_dynamic_client_is_registered_anew(
    port: int | None, ask_anew: bool
) -> None:
    run = Run(replace(DYNAMIC, redirect_port=fixed_port() if port is None else port))
    item = run.run(OLD, ask_anew)
    assert isinstance(item, OAuthItem) and item.client_id == "made-up-client-1"


def test_a_reused_client_the_service_refuses_is_registered_anew_once() -> None:
    run = Run(replace(DYNAMIC, redirect_port=fixed_port()))
    run.service.refused_clients = {"made-up-client-old"}
    item = run.run(OLD)
    assert isinstance(item, OAuthItem) and item.client_id == "made-up-client-1"
    assert len(run.browser.opened) == 2
    assert run.asked(1)["redirect_uri"] == run.asked(0)["redirect_uri"]
    assert run.service.registered[0]["redirect_uris"] == [run.asked(1)["redirect_uri"]]


def test_a_new_client_the_service_refuses_is_not_tried_again() -> None:
    run = Run(DYNAMIC)
    run.service.refused_clients = {"made-up-client-1"}
    got = run.run()
    assert isinstance(got, Failure) and got.kind == "needs_user"
    assert len(run.browser.opened) == 1


def test_the_issuer_s_openid_place_is_read_when_the_oauth_one_has_nothing() -> None:
    run = Run()
    run.service.issuer_place = "openid-configuration"
    assert isinstance(run.run(), OAuthItem)
    assert run.service.fetched[:2] == [
        f"{ISSUER}/.well-known/oauth-authorization-server",
        f"{ISSUER}/.well-known/openid-configuration",
    ]


def test_an_issuer_with_no_metadata_is_unavailable() -> None:
    run = Run()
    run.service.issuer_place = None
    got = run.run()
    assert isinstance(got, Failure) and got.kind == "unavailable"
    assert got.message == "notes's issuer gave no metadata at its known places."
    assert run.browser.opened == []


def test_the_server_s_metadata_at_its_origin_is_read_second() -> None:
    run = Run()
    run.service.resource_place = ""
    assert isinstance(run.run(), OAuthItem)
    none_there = Run()
    none_there.service.resource_place = None
    got = none_there.run()
    assert isinstance(got, Failure) and got.kind == "unavailable"
    assert got.message == "notes gave no resource metadata at its known places."


def test_a_service_out_of_reach_says_only_that() -> None:
    run = Run()
    run.service.unreachable = True
    got = run.run()
    assert isinstance(got, Failure) and got.kind == "unavailable"
    assert got.message == "notes's metadata could not be reached."


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(201, json={}),
        httpx.Response(201, json={"client_id": ""}),
        httpx.Response(400, json={"client_id": "made-up-client-x"}),
    ],
    ids=["no id", "empty id", "refused"],
)
def test_a_registration_that_gives_no_client_stops_before_the_browser(
    answer: httpx.Response,
) -> None:
    port = fixed_port()
    run = Run(replace(DYNAMIC, redirect_port=port))
    run.service.registration = answer
    got = run.run()
    assert isinstance(got, Failure) and got.kind == "unavailable"
    assert got.message.startswith("notes's registration did not give a client (")
    assert run.browser.opened == []
    assert port_is_free(port)


def test_a_typed_client_known_already_is_not_asked_for() -> None:
    run = Run()
    known = KnownClient("made-up-client-old", Secret("s", "made-up-old-secret"))
    item = run.run(known)
    assert isinstance(item, OAuthItem) and item.client_id == "made-up-client-old"
    assert run.typed == []
    assert run.service.forms[0]["client_secret"] == "made-up-old-secret"
    # Asked anew, you type another.
    item = run.run(known, True)
    assert isinstance(item, OAuthItem) and item.client_id == "made-up-client"


@pytest.mark.parametrize(
    ("client", "asked"),
    [
        (("", Secret("s", "made-up")), "a client's id and its secret"),
        (("made-up-client", Secret("s", "")), "a client's id and its secret"),
        (("", None), "a client's id"),
    ],
)
def test_a_typed_client_left_blank_opens_no_browser(
    client: tuple[str, Secret | None], asked: str
) -> None:
    run = Run(replace(SIGN_IN, client_secret=client[1] is not None))
    run.client = client
    got = run.run()
    assert isinstance(got, Failure) and got.kind == "needs_user"
    assert got.message == f"notes needs {asked} to sign in."
    assert run.browser.opened == []


@pytest.mark.parametrize("between", [" ", ","])
def test_a_sign_in_with_a_box_left_unticked_is_refused(between: str) -> None:
    run = Run(replace(SIGN_IN, scopes=("notes.read", "notes.write", "notes.star")))
    run.service.exchange["scope"] = between.join(("notes.read", "notes.star", "openid"))
    got = run.run()
    assert isinstance(got, Failure) and got.kind == "needs_user"
    assert got.message == (
        "Some of the boxes weren't ticked, and all of them are needed. Sign in"
        " again and tick every box."
    )


@pytest.mark.parametrize(
    "scope", ["notes.write notes.read", "everything", "", None], ids=str
)
def test_a_grant_of_all_or_in_other_words_is_taken(scope: str | None) -> None:
    run = Run()
    run.service.exchange["scope"] = scope
    assert isinstance(run.run(), OAuthItem)


def test_a_typed_client_with_no_secret_sends_none() -> None:
    run = Run(replace(SIGN_IN, client_secret=False))
    item = run.run()
    assert isinstance(item, OAuthItem) and item.client_secret is None
    assert run.typed == [False]
    assert "client_secret" not in run.service.forms[0]
