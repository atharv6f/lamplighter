"""Two harness processes on one sign-in: one refresh between them, and each kill point.

The token endpoint is a made-up one on a loopback port, served by the
test. Each process is `tests.refresh_process`, on one JSON file of
made-up items and one lock folder. A sign-in or sign-out is run by the
test's own process, on the same file and folder.
"""

import asyncio
import json
import subprocess
import sys
import threading
from collections.abc import Iterator
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest

from lamplighter.adapters import SystemClock
from lamplighter.adapters.broker import OAuthBroker, ServerSignIn, SignInWritten
from lamplighter.adapters.broker.item import (
    OAuthItem,
    bound_values,
    decoded,
    encoded,
    item_name,
)
from lamplighter.ports import Failure, HttpServer, Secret
from tests.broker_world import SIGN_IN, URL, oauth_item
from tests.refresh_process import FileSecrets

ROOT = Path(__file__).parents[1]


class Endpoint:
    """A token endpoint that gives new tokens for each refresh token it still takes.

    With `rotates_at_once`, a refresh token is taken once, as Slack's are
    after their grace; otherwise every one it gave stays good, as
    Google's do.
    """

    def __init__(self, rotates_at_once: bool) -> None:
        self.rotates_at_once = rotates_at_once
        self.refreshes = 0
        self.good = {"made-up-refresh-0"}
        self.asked = threading.Event()
        self.gate = threading.Event()
        self.gate.set()
        self._lock = threading.Lock()

    def answer(self, form: dict[str, str]) -> tuple[int, dict[str, object]]:
        self.asked.set()
        # A test clears the gate to hold a refresh while it is asked.
        self.gate.wait(timeout=60)
        with self._lock:
            sent = form.get("refresh_token", "")
            if sent not in self.good:
                return 400, {"error": "invalid_grant"}
            self.refreshes += 1
            new = f"made-up-refresh-{self.refreshes}"
            if self.rotates_at_once:
                self.good.discard(sent)
            self.good.add(new)
            return 200, {
                "access_token": f"made-up-access-{self.refreshes}",
                "refresh_token": new,
                "expires_in": 3_600,
                "token_type": "Bearer",
            }


@pytest.fixture
def served(request: pytest.FixtureRequest) -> Iterator[tuple[Endpoint, str]]:
    endpoint = Endpoint(getattr(request, "param", False))

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers["Content-Length"])
            form = parse_qs(self.rfile.read(length).decode("ascii"))
            status, body = endpoint.answer({k: v[0] for k, v in form.items()})
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield endpoint, f"http://127.0.0.1:{server.server_address[1]}/token"
    finally:
        server.shutdown()
        server.server_close()


def stored(tmp_path: Path, endpoint_url: str) -> Path:
    """A store holding the first sign-in, with no access token saved yet."""
    sign_in = replace(SIGN_IN, token_endpoint=endpoint_url)
    item = oauth_item(bound=bound_values(sign_in, HttpServer("http", URL)))
    value = encoded("notes", item)
    assert isinstance(value, Secret)
    path = tmp_path / "store.json"
    path.write_text(json.dumps({item_name("notes"): value.reveal()}))
    return path


def started(
    store: Path, lock_folder: Path, url: str, kill: str = ""
) -> subprocess.Popen[str]:
    command = [
        sys.executable,
        "-m",
        "tests.refresh_process",
        str(store),
        str(lock_folder),
        url,
    ]
    return subprocess.Popen(
        [*command, *([kill] if kill else [])],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def said(process: subprocess.Popen[str]) -> str:
    out, err = process.communicate(timeout=60)
    assert process.returncode == 0, err
    return out.strip()


def test_two_processes_asking_at_once_make_one_refresh(
    tmp_path: Path, served: tuple[Endpoint, str]
) -> None:
    endpoint, url = served
    for round_number in range(1, 21):
        folder = tmp_path / f"round-{round_number}"
        folder.mkdir()
        store = stored(folder, url)
        pair = [started(store, folder / "locks", url) for _ in range(2)]
        tokens = [said(process) for process in pair]
        assert tokens == [f"made-up-access-{round_number}"] * 2
        assert endpoint.refreshes == round_number
        endpoint.good = {"made-up-refresh-0"}


@pytest.mark.parametrize(
    "served", [False, True], indirect=True, ids=["keeps", "rotates"]
)
def test_a_kill_after_the_save_leaves_the_new_sign_in(
    tmp_path: Path, served: tuple[Endpoint, str]
) -> None:
    endpoint, url = served
    store = stored(tmp_path, url)
    killed = started(store, tmp_path / "locks", url, "after_put")
    killed.communicate(timeout=60)
    assert killed.returncode == 9
    assert said(started(store, tmp_path / "locks", url)) == "made-up-access-1"
    assert endpoint.refreshes == 1


@pytest.mark.parametrize(
    ("served", "next_one"),
    [(False, "made-up-access-2"), (True, "needs_user")],
    indirect=["served"],
    ids=["keeps", "rotates"],
)
def test_a_kill_between_the_answer_and_the_save_is_the_one_gap(
    tmp_path: Path, served: tuple[Endpoint, str], next_one: str
) -> None:
    endpoint, url = served
    store = stored(tmp_path, url)
    before = store.read_text()
    killed = started(store, tmp_path / "locks", url, "before_put")
    killed.communicate(timeout=60)
    assert killed.returncode == 9
    assert store.read_text() == before
    # A service that takes a refresh token once has already spent the saved
    # one: only you can sign in again.
    assert said(started(store, tmp_path / "locks", url)) == next_one
    assert endpoint.refreshes == (1 if next_one == "needs_user" else 2)


def written_here(store: Path, lock_folder: Path, url: str, sign_out: bool) -> object:
    """Save a new sign-in, or sign out, from this process."""
    sign_in = replace(SIGN_IN, token_endpoint=url)
    new = oauth_item(
        bound=bound_values(sign_in, HttpServer("http", URL)),
        refresh_token=Secret("connector_notes_refresh", "made-up-refresh-signed-in"),
    )

    async def scenario() -> SignInWritten | Failure:
        async with httpx.AsyncClient(trust_env=False) as http:
            broker = OAuthBroker(
                {"notes": ServerSignIn(HttpServer("http", URL), sign_in)},
                FileSecrets(store, None),
                SystemClock(),
                http,
                str(lock_folder),
                lambda secret: None,
            )
            if sign_out:
                return await broker.sign_out("notes")
            return await broker.save_sign_in("notes", new)

    return asyncio.run(scenario())


@pytest.mark.parametrize("sign_out", [False, True], ids=["sign-in", "sign-out"])
def test_a_sign_in_or_out_waits_for_a_refresh_in_another_process(
    tmp_path: Path, served: tuple[Endpoint, str], sign_out: bool
) -> None:
    endpoint, url = served
    store = stored(tmp_path, url)
    endpoint.gate.clear()
    refreshing = started(store, tmp_path / "locks", url)
    assert endpoint.asked.wait(timeout=60)
    threading.Timer(1.0, endpoint.gate.set).start()
    got = written_here(store, tmp_path / "locks", url, sign_out)
    assert isinstance(got, SignInWritten)
    assert said(refreshing) == "made-up-access-1"
    values = json.loads(store.read_text())
    if sign_out:
        assert item_name("notes") not in values
        return
    item = decoded("notes", Secret("x", values[item_name("notes")]))
    assert isinstance(item, OAuthItem)
    assert item.refresh_token.reveal() == "made-up-refresh-signed-in"
