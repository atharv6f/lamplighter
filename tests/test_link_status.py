"""The service commands ask the running service over the owner link."""

import asyncio
from collections.abc import Mapping
from pathlib import Path

import pytest

from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.app import link_status
from lamplighter.app.link_status import NO_STATUS, UNREAD, ask_status, is_working
from lamplighter.app.service import run_service
from lamplighter.core import status_text
from lamplighter.core.link import status_record
from lamplighter.core.status_text import StatusFacts
from lamplighter.ports import owner_wire
from lamplighter.ports.owner_link import refusal
from lamplighter.ports.owner_records import (
    LinkHelloReturns,
    SettingsGetReturns,
    StatusGetReturns,
)
from tests.owner_link.samples import sample_record
from tests.played_service import Frame, Played, with_server, write
from tests.service_kit import ended, served, stop_politely, until
from tests.test_status_of_record import BUSY, SETTINGS
from tests.test_status_text import FACTS

HELLO_RESULT = owner_wire.to_wire(sample_record(LinkHelloReturns))


def test_the_status_is_asked_of_the_running_service(short_tmp: Path) -> None:
    made = served(short_tmp, paired=False)

    async def scene() -> str | None:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        path = made.folder / SOCKET_FILE
        await until(path.exists, "open its socket")
        text = await ask_status(path)
        stop_politely()
        assert await ended(running) == 0
        return text

    text = asyncio.run(scene())
    assert text is not None and text.startswith("Up since ")
    assert "Telegram: not set up." in text


def made_up(path: Path, answers: Mapping[str, Frame]) -> Played:
    """Give a made-up service: each call gets the answer its method names.

    An answer is a result or an error that carries a refusal. A call whose
    method has none gets nothing at all.
    """

    async def answer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        while (call := await played.read(reader)) is not None:
            method = call.get("method")
            found = answers.get(method) if isinstance(method, str) else None
            if found is not None:
                write(writer, {"jsonrpc": "2.0", "id": call.get("id"), **found})
                await writer.drain()

    played = Played(path, answer)
    return played


def refused(reason: str, words: str) -> Frame:
    data = owner_wire.to_wire(refusal(reason, words))
    return {"error": {"code": -32000, "message": words, "data": data}}


HELLOED: dict[str, Frame] = {"link.hello": {"result": HELLO_RESULT}}


def status_answers(facts: StatusFacts) -> dict[str, Frame]:
    """Give a made-up service's answers that give the status of `facts`."""
    status = status_record(facts, reading=False, results_waiting=0, keep_here=False)
    returns = StatusGetReturns(status=status, revs={}, at_pos=0)
    settings = SettingsGetReturns(settings=SETTINGS, rev="made-up-rev", at_pos=0)
    return {
        **HELLOED,
        "status.get": {"result": owner_wire.to_wire(returns)},
        "settings.get": {"result": owner_wire.to_wire(settings)},
    }


def test_with_no_service_there_is_no_status(short_tmp: Path) -> None:
    assert asyncio.run(ask_status(short_tmp / "none.sock")) is None


def test_a_service_that_refuses_gives_its_words(short_tmp: Path) -> None:
    starting = made_up(
        short_tmp / SOCKET_FILE,
        {"link.hello": refused("not_ready", "Made-up: still starting.")},
    )
    asked = with_server(starting, ask_status(starting.path))
    assert asyncio.run(asked) == "Made-up: still starting."
    calls = [frame.get("method") for frame in starting.frames]
    assert calls == ["link.hello"]


def test_a_refused_status_gives_its_words(short_tmp: Path) -> None:
    answers: dict[str, Frame] = {
        **HELLOED,
        "status.get": refused("not_ready", "Made-up: not yet."),
    }
    played = made_up(short_tmp / SOCKET_FILE, answers)
    assert asyncio.run(with_server(played, ask_status(played.path))) == (
        "Made-up: not yet."
    )


def test_a_status_that_does_not_read_says_so(short_tmp: Path) -> None:
    answers: dict[str, Frame] = {
        **HELLOED,
        "status.get": {"result": {"status": "made-up"}},
        "settings.get": {"result": {"settings": "made-up"}},
    }
    played = made_up(short_tmp / SOCKET_FILE, answers)
    assert asyncio.run(with_server(played, ask_status(played.path))) == UNREAD


def test_a_status_not_given_in_time_is_said(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(link_status, "STATUS_S", 0.05)
    silent = made_up(short_tmp / SOCKET_FILE, HELLOED)
    assert asyncio.run(with_server(silent, ask_status(silent.path))) == NO_STATUS
    calls = [frame.get("method") for frame in silent.frames]
    assert calls == ["link.hello", "status.get"]


def test_a_made_up_service_s_status_reads_as_its_facts_say(short_tmp: Path) -> None:
    played = made_up(short_tmp / SOCKET_FILE, status_answers(BUSY))
    text = asyncio.run(with_server(played, ask_status(played.path)))
    assert text == status_text(BUSY)
    idle = made_up(short_tmp / "idle.sock", status_answers(FACTS))
    assert asyncio.run(with_server(idle, ask_status(idle.path))) == status_text(FACTS)


def test_a_service_says_whether_it_works(short_tmp: Path) -> None:
    busy = made_up(short_tmp / SOCKET_FILE, status_answers(BUSY))
    assert asyncio.run(with_server(busy, is_working(busy.path)))
    idle = made_up(short_tmp / "idle.sock", status_answers(FACTS))
    assert not asyncio.run(with_server(idle, is_working(idle.path)))


def test_a_service_that_cannot_say_does_not_hold_an_update(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(link_status, "STATUS_S", 0.05)
    assert not asyncio.run(is_working(short_tmp / "none.sock"))
    answers: dict[str, dict[str, Frame]] = {
        "refuses": {**HELLOED, "status.get": refused("not_ready", "Made-up.")},
        "other": {**HELLOED, "status.get": {"result": {"status": "made-up"}}},
        "silent": HELLOED,
    }
    for name, given in answers.items():
        played = made_up(short_tmp / f"{name}.sock", given)
        assert not asyncio.run(with_server(played, is_working(played.path))), name
