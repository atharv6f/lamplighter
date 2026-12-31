"""Each reader of sent documents gives what is there, and fails in words for you."""

import asyncio

import httpx
import pytest

from lamplighter.adapters.google_drive import GoogleDrive
from lamplighter.adapters.in_memory import InMemorySentDocuments
from lamplighter.ports import (
    Failure,
    FailureKind,
    Secret,
    SentDocument,
    SentDocuments,
)
from tests.made_up_drive import MadeUpDrive

ACCOUNT, TRIP = "drive2", "1Trip_plan-x"
TOKEN = "made-up-token"
AT = "2026-12-28T09:30:00.000Z"
DOCUMENT = SentDocument(b"a made-up Word file", AT)


class World:
    """A reader under test, with one document in its app."""

    def __init__(self, kind: str) -> None:
        self.drive = MadeUpDrive({TRIP: (DOCUMENT.word_file, AT)})
        self.memory = InMemorySentDocuments()
        self.memory.held[(ACCOUNT, TRIP)] = DOCUMENT
        self.refused: list[str] = []
        self.token: Secret | Failure = Secret(ACCOUNT, TOKEN)
        self.reader: SentDocuments = (
            self.memory if kind == "in_memory" else self.over_http()
        )

    def over_http(self) -> GoogleDrive:
        async def token(account: str) -> Secret | Failure:
            assert account == ACCOUNT
            return self.token

        async def renew(account: str, refused: Secret) -> Secret | Failure:
            self.refused.append(refused.reveal())
            return Secret(account, "made-up-newer")

        return GoogleDrive(token, renew, httpx.MockTransport(self.drive.answer))

    def trash(self) -> None:
        self.drive.trash.add(TRIP)
        self.memory.held[(ACCOUNT, TRIP)] = None

    def read(self, document: str = TRIP) -> SentDocument | Failure:
        return asyncio.run(self.reader.read(ACCOUNT, document))


@pytest.fixture(params=["in_memory", "google"])
def world(request: pytest.FixtureRequest) -> World:
    return World(request.param)


@pytest.fixture
def google() -> World:
    return World("google")


def test_a_document_is_given_as_it_is_there_now(world: World) -> None:
    assert world.read() == DOCUMENT


def test_one_in_the_trash_or_gone_is_not_there(world: World) -> None:
    for found in (world.read("another"), world.trash() or world.read()):
        assert isinstance(found, Failure)
        assert (found.kind, found.effect) == ("invalid_input", "none")


@pytest.mark.parametrize("document", ["", "../about", "a/b", "a?b", "x" * 201])
def test_what_can_be_no_id_is_asked_of_nobody(world: World, document: str) -> None:
    found = world.read(document)
    assert isinstance(found, Failure) and found.kind == "invalid_input"
    assert world.drive.asked == []


@pytest.mark.parametrize(
    ("status", "reason", "kind"),
    [
        (429, "", "throttled"),
        (403, "userRateLimitExceeded", "throttled"),
        (403, "accessNotConfigured", "denied"),
        (403, "insufficientPermissions", "needs_user"),
        (401, "", "needs_user"),
        (403, "", "denied"),
        (500, "", "unavailable"),
    ],
)
def test_what_google_refuses_is_given_as_the_failure_it_is(
    google: World, status: int, reason: str, kind: FailureKind
) -> None:
    body = {"error": {"errors": [{"reason": reason}], "message": "Jo's file"}}
    google.drive.refuse = lambda _: httpx.Response(status, json=body)
    found = google.read()
    assert isinstance(found, Failure) and found.kind == kind
    assert "Jo" not in found.message
    assert ("console.cloud" in found.message) == (reason == "accessNotConfigured")


def test_a_token_google_turned_down_is_renewed_once(google: World) -> None:
    def old_one(request: httpx.Request) -> httpx.Response | None:
        old = request.headers["Authorization"] == f"Bearer {TOKEN}"
        return httpx.Response(401) if old else None

    google.drive.refuse = old_one
    assert google.read() == DOCUMENT
    assert google.refused == [TOKEN]


def test_a_sign_in_that_is_not_there_asks_google_nothing(google: World) -> None:
    google.token = Failure("needs_user", "none", "Sign in.", "made-up")
    assert google.read() == google.token
    assert google.drive.asked == []


def test_an_answer_that_does_not_read_is_a_failure(google: World) -> None:
    google.drive.refuse = lambda _: httpx.Response(200, text="<html>")
    found = google.read()
    assert isinstance(found, Failure) and found.kind == "unavailable"


def test_nobody_is_followed_to_another_address(google: World) -> None:
    away = {"Location": "https://bad.example/"}
    google.drive.refuse = lambda _: httpx.Response(302, headers=away)
    assert isinstance(google.read(), Failure)
    assert {each.url.host for each in google.drive.asked} == {"www.googleapis.com"}
