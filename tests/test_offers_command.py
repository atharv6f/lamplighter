"""`lamplighter offers`: made-up chats read back, looked at and marked."""

import asyncio
import io
import json
import os
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast

import pytest

from lamplighter.adapters import ScriptedBreak, ScriptedReply
from lamplighter.adapters.memory_files import FileMemoryStore
from lamplighter.adapters.sqlite import SqliteJobStore
from lamplighter.app.connector_servers import ReadyServers
from lamplighter.app.main import main
from lamplighter.app.model_settings import YourServer
from lamplighter.app.offer_marks import (
    LookedAt,
    offer_book,
    shown_yet,
    silent_try_worked,
)
from lamplighter.app.offers import (
    OfferParts,
    known_jobs,
    mark_offers,
    model_on_this_mac,
    offer_words,
)
from lamplighter.app.owner import Owner, write_owner
from lamplighter.app.single_instance import lock_store
from lamplighter.core import NO_CONFIG, Around, KnownJob, Reason, Reply, fold_reply
from lamplighter.ports import (
    Event,
    EventLog,
    Failure,
    FailureKind,
    Message,
    ModelRequest,
    TextPart,
)
from scripts.made_up_jobs import jobs_in, set_jobs, write_jobs
from tests.check_draft_kit import USAGE
from tests.config_kit import loaded, put_in_use
from tests.fake_clock import FakeClock
from tests.memory_kit import YOU, item
from tests.model_by_request import Choose, ModelByRequest
from tests.offer_log import FRIDAY, OfferLog, before, choosing
from tests.settings_text import with_local
from tests.sqlite.helpers import opened
from tests.test_check_drafting import Health, model_set
from tests.test_trace_commands import saved, settings

BRIEF = "Add up the rows. " * 100
JOBS = f'zone = "UTC"\n[[jobs]]\nid = "sums"\nevery_minutes = 30\nbrief = "{BRIEF}"\n'
MAIL = "Did the plumber mail?"
NOT_SHOWN_YET = (
    "Your chats offer nothing by themselves until you've marked 4 repeats and wanted"
    " three in four of them. So far: 0 marked, 0 wanted."
)


class ReadOnly:
    """The one call of an event log that the command makes."""

    def __init__(self, events: list[Event]) -> None:
        self._events = events

    async def tail(self, after: int, limit: int) -> list[Event]:
        return [event for event in self._events if event.pos > after][:limit]


async def reply_of(choose: Choose, request: ModelRequest) -> Reply:
    """Give a made-up model's whole reply to the request."""
    stream = ModelByRequest(choose).stream(request)
    return fold_reply([event async for event in stream])


class Offers:
    """The command over a made-up log, with what it asked and printed."""

    def __init__(self, store: Path, log: OfferLog) -> None:
        self.store, self.log = store, log
        self.model: Choose = lambda _request: choosing("a")
        self.looks: list[str] = []
        self.out, self.errors = io.StringIO(), io.StringIO()

    def run(self, *answers: str) -> int:
        """Run it with these answers, then the end of the input."""
        self.out, self.errors = io.StringIO(), io.StringIO()
        clock = FakeClock()
        clock.wall = FRIDAY + timedelta(hours=1)
        left = [f"{answer}\n" for answer in answers]
        parts = OfferParts(
            log=cast(EventLog, ReadOnly(self.log.events)),
            book=offer_book(self.store),
            around=Around(jobs=(), facts=(), connected=()),
            zone=UTC,
            clock=clock,
            model=self._answer,
            ask=lambda: left.pop(0) if left else "",
            out=self.out,
            errors=self.errors,
        )
        return asyncio.run(mark_offers(parts))

    async def _answer(self, request: ModelRequest) -> Reply:
        (part,) = request.messages[0].parts
        assert isinstance(part, TextPart)
        self.looks.append(part.text)
        return await reply_of(self.model, request)

    def rows(self) -> list[LookedAt]:
        rows = offer_book(self.store).rows()
        assert not isinstance(rows, Failure)
        return list(rows)


def one_chat(store: Path) -> Offers:
    log = OfferLog()
    log.chat("other", "How tall is a giraffe?", before(2))
    log.chat("mail", MAIL)
    return Offers(store, log)


def test_an_offer_is_shown_with_its_line_and_your_mark_is_kept(tmp_path: Path) -> None:
    offers = one_chat(tmp_path)
    assert offers.run("maybe", "Y") == 0, offers.errors.getvalue()
    question = "Would you have wanted that? [y/n/s to skip]\n"
    assert offers.out.getvalue() == (
        "2 replies in the last 28 days. The model on this Mac looks at up to 1 of"
        " them, some seconds each.\n.\n"
        "\n1 of 1\n"
        f"Friday 18 December, you typed: {MAIL}\n"
        "It would have offered: Connect gmail\n"
        f"Because you typed on Friday 18 December: {MAIL}\n"
        f"{question}{question}"
        "connect: 1 offered, 1 wanted, 0 not wanted\n"
        f"{NOT_SHOWN_YET}\n"
    )
    (row,) = offers.rows()
    assert (row.session_id, row.run_id, row.day) == ("mail", "r-2", "2026-12-18")
    assert (row.kind, row.wanted) == ("connect", True)


def test_the_book_holds_no_word_of_a_chat(tmp_path: Path) -> None:
    offers = one_chat(tmp_path)
    offers.run("n")
    saved = (tmp_path / "offers.jsonl").read_text("utf-8")
    assert set(json.loads(saved)) == {
        *("at", "session_id", "run_id", "day", "kind", "wanted")
    }
    assert "plumber" not in saved


def test_a_reply_is_looked_at_once(tmp_path: Path) -> None:
    offers = one_chat(tmp_path)
    offers.model = lambda _request: choosing("nothing")
    assert offers.run() == 0
    assert offers.run() == 0
    assert len(offers.looks) == 1
    assert offers.out.getvalue().endswith(
        f"Nothing would have been offered so far.\n{NOT_SHOWN_YET}\n"
    )
    assert [(row.kind, row.wanted) for row in offers.rows()] == [(None, None)]


def test_an_offer_you_did_not_come_to_is_found_again(tmp_path: Path) -> None:
    offers = one_chat(tmp_path)
    assert offers.run() == 0
    assert not offers.rows()
    assert offers.run("s") == 0
    assert offers.out.getvalue().endswith(
        f"connect: 1 offered, 0 wanted, 0 not wanted\n{NOT_SHOWN_YET}\n"
    )
    offers.run()
    assert len(offers.looks) == 2


def test_a_chat_offers_one_thing_a_day(tmp_path: Path) -> None:
    offers = one_chat(tmp_path)
    offers.log.chat("mail", "Any other mail?")
    offers.run("y")
    assert len(offers.looks) == 1
    offers.log.chat("mail", "And mail from Ola?")
    offers.run()
    assert len(offers.looks) == 1
    offers.log.chat("mail", MAIL, FRIDAY + timedelta(minutes=30))
    offers.log.chat("elsewhere", MAIL)
    offers.run("n")
    assert len(offers.looks) == 2


def test_a_log_of_any_length_is_read_whole(tmp_path: Path) -> None:
    log = OfferLog()
    for number in range(300):
        log.chat("long", f"Made-up question {number}", before(40))
    log.chat("mail", MAIL)
    assert len(log.events) > 1_000
    offers = Offers(tmp_path, log)
    offers.run("y")
    assert len(offers.rows()) == 1


def test_a_choice_that_can_t_be_read_is_said_and_is_no_offer(tmp_path: Path) -> None:
    offers = one_chat(tmp_path)
    offers.model = lambda _: ScriptedReply((TextPart("Hm"),), "max_output", USAGE)
    assert offers.run() == 0
    assert "1 looks gave no choice that could be read" in offers.out.getvalue()
    assert [row.kind for row in offers.rows()] == [None]


def test_a_model_that_fails_stops_the_command_and_saves_nothing(tmp_path: Path) -> None:
    offers = one_chat(tmp_path)
    down = Failure(kind="unavailable", effect="none", message="Down.", source="model")
    offers.model = lambda _: ScriptedBreak((), down)
    assert offers.run() == 1
    assert offers.errors.getvalue() == "Down.\n"
    assert not offers.rows()


@pytest.mark.parametrize("kind", ["timeout", "too_large"])
def test_a_look_that_fails_alone_does_not_stop_the_others(
    tmp_path: Path, kind: FailureKind
) -> None:
    offers = one_chat(tmp_path)
    offers.log.chat("slow", "Any mail from the slow one?")
    offers.log.chat("last", MAIL)
    failed = Failure(kind=kind, effect="none", message="Too long.", source="model")

    def one_fails(request: ModelRequest) -> ScriptedReply | ScriptedBreak:
        slow = "slow one" in str(request.messages)
        return ScriptedBreak((), failed) if slow else choosing("a")

    offers.model = one_fails
    assert offers.run("y", "n") == 0
    marks = {row.session_id: row.wanted for row in offers.rows()}
    assert marks == {"mail": True, "slow": None, "last": False}


def test_offers_found_before_the_model_went_down_are_still_asked_about(
    tmp_path: Path,
) -> None:
    offers = one_chat(tmp_path)
    offers.log.chat("last", MAIL)
    down = Failure(kind="unavailable", effect="none", message="Down.", source="model")
    replies = [choosing("a"), ScriptedBreak((), down)]
    offers.model = lambda _: replies.pop(0)
    assert offers.run("y") == 1
    assert offers.errors.getvalue() == "Down.\n"
    assert [(row.session_id, row.wanted) for row in offers.rows()] == [("mail", True)]


def test_a_broken_book_stops_the_command(tmp_path: Path) -> None:
    (tmp_path / "offers.jsonl").write_text("not a row\n", encoding="utf-8")
    offers = one_chat(tmp_path)
    assert offers.run() == 1
    assert not offers.looks
    assert "is not a row of the offers" in offers.errors.getvalue()


def test_no_text_of_a_chat_can_move_the_cursor(tmp_path: Path) -> None:
    log = OfferLog()
    log.chat("mail", "Any mail \x1b[2J?")
    offers = Offers(tmp_path, log)
    offers.run("n")
    assert "\x1b" not in offers.out.getvalue()
    assert "\\x1b[2J" in offers.out.getvalue()


def test_a_repeat_is_asked_for_first_and_shown_with_its_end(tmp_path: Path) -> None:
    log = OfferLog()
    for days in (14, 7, 0):
        log.chat(f"mail-{days}", MAIL, before(days))
    offers = Offers(tmp_path, log)
    asked: list[ModelRequest] = []

    def next_week(request: ModelRequest) -> ScriptedReply:
        asked.append(request)
        # The earlier days have one offer, of the account that isn't connected.
        if request.tools:
            return choosing("nothing")
        end = '{"next": "a", "needs": "", "over_when": "the plumber has mailed"}'
        return ScriptedReply((TextPart(end),), "end", USAGE)

    offers.model = next_week
    offers.run("y")
    said = offers.out.getvalue()
    assert "offered: Do this every Friday until the plumber has mailed\n" in said
    assert "Because you typed on Friday 11 December" in said
    assert [row.kind for row in offers.rows()] == [None, None, "repeat"]
    assert len([request for request in asked if not request.tools]) == 1


def test_a_repeat_that_needs_you_gives_way_to_another_offer(tmp_path: Path) -> None:
    log = OfferLog()
    for days in (14, 7, 0):
        log.chat(f"mail-{days}", MAIL, before(days))
    offers = Offers(tmp_path, log)

    def needs(request: ModelRequest) -> ScriptedReply:
        if request.tools:
            return choosing("a")
        need = '{"next": "a", "needs": "a name", "over_when": ""}'
        return ScriptedReply((TextPart(need),), "end", USAGE)

    offers.model = needs
    offers.run("y", "y", "y")
    assert [row.kind for row in offers.rows()] == ["connect"] * 3


@pytest.mark.parametrize(
    ("marks", "shown"),
    [
        ((True, True, True), False),
        ((True, True, True, False), True),
        ((True, True, False, False), False),
        ((True, True, True, None), False),
    ],
)
def test_a_chat_shows_an_offer_only_once_you_wanted_most(
    marks: tuple[bool | None, ...], shown: bool
) -> None:
    rows = [LookedAt("", "s", "r", "2026-12-18", "repeat", mark) for mark in marks]
    other = [LookedAt("", "s", "r", "2026-12-18", "connect", True)] * 9
    assert silent_try_worked([*rows, *other]) is shown
    assert shown_yet(rows).startswith("Your chats now offer") is shown


@pytest.mark.parametrize(
    ("reason", "words"),
    [
        (Reason("watch", "", "https://a.example"), "Tell you when https://a.example"),
        (Reason("remember", ""), "Remember this about you"),
        (Reason("skill", "", "x"), "Save how you want this done as a skill"),
        (Reason("repeat", "Do this every Friday"), "Do this every Friday"),
    ],
)
def test_an_offer_is_worded_for_you(reason: Reason, words: str) -> None:
    assert offer_words(reason).startswith(words)


def test_the_jobs_are_read_by_name_with_the_start_of_their_brief(
    tmp_path: Path,
) -> None:
    connection = opened(tmp_path / "state.db")
    saved = SqliteJobStore(connection)
    assert asyncio.run(known_jobs(saved)) == ()
    asyncio.run(set_jobs(connection, jobs_in(JOBS)))
    assert asyncio.run(known_jobs(saved)) == (KnownJob("Sums", BRIEF[:300]),)
    connection.execute("UPDATE jobs SET setup = '{}'")
    assert isinstance(asyncio.run(known_jobs(saved)), Failure)


def refusal(tmp_path: Path, up: bool, by_us: bool, service_runs: bool) -> str | None:
    """Say why the made-up local model is not asked, or None when it is."""
    config = loaded(tmp_path, with_local())
    if by_us:
        mine = YourServer("lamplighter", "", "/made-up/model.gguf")
        models = tuple(
            replace(entry, local=None, yours=mine) if entry.name == "local" else entry
            for entry in config.models
        )
        config = replace(config, models=models)
    model = ModelByRequest(lambda _request: choosing("a"))
    found = replace(model_set(config, model), health={"local": Health(up)})

    async def scenario() -> str | None:
        ask = await model_on_this_mac(config, found, service_runs)
        if isinstance(ask, Failure):
            return ask.message.partition(".")[0]
        told = Message("user", (TextPart("Made up."),))
        await ask(ModelRequest((), (told,), (), 10, (), 1_000, 0))
        assert len(model.requests) == 1
        return None

    return asyncio.run(scenario())


@pytest.mark.parametrize(
    ("up", "by_us", "service_runs", "answer"),
    [
        (True, False, True, None),
        (True, True, False, None),
        (False, False, False, "No model on this Mac answers"),
        (
            True,
            True,
            True,
            "The model is in use by Lamplighter, and a second copy could fill this"
            " Mac's memory",
        ),
    ],
)
def test_only_a_model_on_this_mac_is_asked_and_never_loaded_twice(
    tmp_path: Path, up: bool, by_us: bool, service_runs: bool, answer: str | None
) -> None:
    assert refusal(tmp_path, up, by_us, service_runs) == answer


def test_a_paid_model_is_never_asked_even_when_a_route_names_it(
    tmp_path: Path,
) -> None:
    config = loaded(tmp_path, with_local())
    routes = tuple(
        replace(route, models=("frontier", "local")) for route in config.routes
    )
    config = replace(config, routes=routes)
    paid = ModelByRequest(lambda _request: choosing("a"))
    down = replace(model_set(config, paid), health={"local": Health(False)})
    asked = asyncio.run(model_on_this_mac(config, down, False))
    assert isinstance(asked, Failure)
    assert asked.message.startswith("No model on this Mac answers")


def test_the_command_is_built_on_what_the_app_has_around_your_chats(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    path, store = settings(tmp_path), tmp_path / "store"
    saved(tmp_path, [])
    put_in_use(Path(path))
    write_jobs(store, JOBS)
    asyncio.run(FileMemoryStore(store / "memory").put(item(), YOU))
    write_owner(store, Owner(zone="Asia/Tokyo"))
    built: list[OfferParts] = []
    told: list[bool] = []

    async def noted(parts: OfferParts) -> int:
        built.append(parts)
        return 0

    async def runs(_config: object, _models: object, service_runs: bool) -> object:
        told.append(service_runs)
        return reply_of

    def ready(_own: str, _store: str, _limits: object) -> ReadyServers:
        return ReadyServers((), ("slack: not reviewed",))

    monkeypatch.setattr("lamplighter.app.main.mark_offers", noted)
    monkeypatch.setattr("lamplighter.app.main.model_on_this_mac", runs)
    monkeypatch.setattr("lamplighter.app.main.ready_servers", ready)
    held = lock_store(store)
    assert held is not None
    assert main(["--config", path, "offers"]) == 0
    os.close(held)
    assert main(["--config", path, "offers"]) == 0
    assert told == [True, False]
    assert [job.name for job in built[0].around.jobs] == ["Sums"]
    assert built[0].around.facts == (item(),)
    assert str(built[0].zone) == "Asia/Tokyo"
    assert "Left out: slack: not reviewed\n" in capsys.readouterr().err


def test_the_command_reads_your_store_and_changes_only_the_book(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    path = settings(tmp_path)
    log = OfferLog()
    log.chat("mail", MAIL, datetime.now(UTC))
    saved(tmp_path, log.events)
    assert main(["--config", path, "offers"]) == 1
    assert capsys.readouterr().err == f"{NO_CONFIG}\n"
    put_in_use(Path(path))

    async def chooses(*_: object) -> object:
        async def ask(request: ModelRequest) -> Reply:
            return await reply_of(lambda _request: choosing("a"), request)

        return ask

    monkeypatch.setattr("lamplighter.app.main.model_on_this_mac", chooses)
    monkeypatch.setattr("sys.stdin", io.StringIO("y\n"))
    database = (tmp_path / "store" / "state.db").read_bytes()
    assert main(["--config", path, "offers"]) == 0, capsys.readouterr().err
    assert "connect: 1 offered, 1 wanted" in capsys.readouterr().out
    assert (tmp_path / "store" / "state.db").read_bytes() == database


def test_with_no_model_running_the_command_says_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = settings(tmp_path)
    saved(tmp_path, [])
    put_in_use(Path(path))
    assert main(["--config", path, "offers"]) == 1
    assert capsys.readouterr().err.startswith("No model on this Mac answers.")
