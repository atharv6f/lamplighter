"""The `first-reply` session: its plan, its play behind a real socket, and its numbers.

The made-up trial gives each chat with no session a new one, acks and
answers each message, and saves each message's run as ended. Time runs
500 times faster than the session's seconds.
"""

import asyncio
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

import scripts.trial.__main__ as trial_main
from lamplighter.app.launchd import Ran
from lamplighter.app.socket_client import read_frame, write_frame
from lamplighter.ports import Event, event_id_for, inbound_event_id, out_id_for
from scripts.numbers import Arrival, ReplyTime, Sending
from scripts.trial.first_reply_plan import (
    ASKS,
    CHATS,
    FEWEST_WORDS,
    MOST_WORDS,
    PER_CHAT,
    FirstReplyPlan,
    draw_first_reply,
)
from scripts.trial.sessions.first_reply import Played, play_first_reply
from scripts.trial.sessions.first_reply_judged import (
    configs_of,
    first_reply_wrong,
    numbers_line,
    timed_messages,
)
from scripts.trial.sessions.kills import Trial
from scripts.trial.socket_client import Line, Talk
from tests.in_use_kit import in_use_of
from tests.invariants import Saved
from tests.scaled_clock import ScaledClock
from tests.service_table.scripted_terminal import Frame, at_socket

STAMP = "20261205T000000Z"
AT = "2026-12-05T01:00:05.000Z"
CAME = "2026-12-05T01:00:02.000Z"
REPLY = "A made-up answer."


class WaitsClock(ScaledClock):
    """A scaled clock that writes each wait of the session's 30 s into `seen`."""

    def __init__(self, seen: list[str]) -> None:
        super().__init__()
        self.seen = seen

    async def sleep(self, seconds: float) -> None:
        """Wait the scaled seconds, writing down a wait between messages."""
        if seconds == 30.0:
            self.seen.append("wait")
        await super().sleep(seconds)


class MadeUpTrial:
    """The trial's service on a socket, with a store of each message's run.

    `sessions` holds each session it gave, and `sent_at` when each message
    first came, in the clock's seconds. `seen` holds, in order, each
    message as it first came, each wait of 30 s, and each ask whether the
    trial is quiet, which `quiet_after` asks answer no to before yes.
    """

    def __init__(self) -> None:
        self.seen: list[str] = []
        self.clock = WaitsClock(self.seen)
        self.sessions: list[str] = []
        self.lines: dict[str, list[str]] = {}
        self.sent_at: list[float] = []
        self.quiet_after = 0

    def quiet(self) -> bool:
        self.seen.append("quiet?")
        self.quiet_after -= 1
        return self.quiet_after < 0

    def read(self) -> Saved:
        found: dict[str, tuple[Event, ...]] = {}
        for session_id, lines in self.lines.items():
            events: list[Event] = []
            for native_id in lines:
                cause = inbound_event_id("terminal", native_id)
                for kind in ("run_started", "run_end"):
                    events.append(_saved(session_id, len(events) + 1, kind, cause))
            found[session_id] = tuple(events)
        return Saved(events=found)

    async def serve(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        hello = await read_frame(reader)
        assert hello is not None
        session_id = hello["session"]
        if session_id is None:
            session_id = f"sess-{len(self.sessions)}"
            self.sessions.append(session_id)
            self.lines[session_id] = []
        assert isinstance(session_id, str)
        attached: Frame = {"type": "attached", "session": session_id, "lines": []}
        await write_frame(writer, attached)
        line = await read_frame(reader)
        assert line is not None
        native_id = str(line["id"])
        await write_frame(writer, {"type": "ack", "id": native_id})
        if native_id not in self.lines[session_id]:
            self.lines[session_id].append(native_id)
            self.sent_at.append(self.clock.monotonic())
            self.seen.append("message")
        show: Frame = {
            "type": "show",
            "kind": "reply",
            "text": REPLY,
            "maybe_duplicate": False,
        }
        await write_frame(writer, show)
        while (frame := await read_frame(reader)) is not None:
            if frame == {"type": "bye"}:
                break
        writer.close()


def _saved(session_id: str, seq: int, kind: str, cause: str) -> Event:
    return Event(
        session_id=session_id,
        seq=seq,
        pos=seq,
        event_id=event_id_for(session_id, seq),
        type=kind,
        v=1,
        payload={},
        at=AT,
        run_id=f"run-{(seq + 1) // 2}",
        step=None,
        duration_ms=None,
        cause=cause,
    )


def _play(folder: Path, made_up: MadeUpTrial, plan: FirstReplyPlan) -> Played:
    async def play() -> Played:
        path = folder / "t.sock"
        server = await asyncio.start_unix_server(made_up.serve, path)
        trial = Trial(
            clock=made_up.clock,
            connect=at_socket(path),
            read=made_up.read,
            printed=lambda: "",
            last_start=lambda: None,
            run_open=_never_open,
            kill=lambda _pid: False,
            kickstart=lambda _pid: False,
            quiet=made_up.quiet,
        )
        try:
            return await asyncio.wait_for(play_first_reply(trial, plan), 60.0)
        finally:
            server.close()

    return asyncio.run(play())


async def _never_open() -> bool:
    return False


# The plan.


def test_a_seed_draws_the_same_plan_every_time() -> None:
    assert draw_first_reply(3, STAMP) == draw_first_reply(3, STAMP)
    three, four = draw_first_reply(3, STAMP), draw_first_reply(4, STAMP)
    texts = [[line.text for line in chat] for chat in three.chats]
    assert texts != [[line.text for line in chat] for chat in four.chats]


def test_sixty_messages_over_six_chats_each_with_its_own_id() -> None:
    plan = draw_first_reply(1, STAMP)
    assert [len(chat) for chat in plan.chats] == [PER_CHAT] * CHATS == [10] * 6
    ids = [line.native_id for chat in plan.chats for line in chat]
    assert len(set(ids)) == 60
    assert all(STAMP in native_id for native_id in ids)


def test_every_message_is_five_to_thirty_words() -> None:
    counts = {len(ask.format(n=42).split()) for ask in ASKS}
    assert (min(counts), max(counts)) == (FEWEST_WORDS, MOST_WORDS) == (5, 30)
    for seed in range(20):
        for chat in draw_first_reply(seed, STAMP).chats:
            assert all(5 <= len(line.text.split()) <= 30 for line in chat)


# The play.


def test_each_chat_is_its_own_session_and_each_message_ends(short_tmp: Path) -> None:
    made_up = MadeUpTrial()
    plan = draw_first_reply(7, STAMP)
    played = _play(short_tmp, made_up, plan)
    assert played.quiet
    assert played.ended == (True,) * 60
    assert [talk.session_id for talk in played.talks] == made_up.sessions
    assert len(set(made_up.sessions)) == 6
    for talk, chat in zip(played.talks, plan.chats, strict=True):
        assert talk.taken == [line.native_id for line in chat]
        assert made_up.lines[str(talk.session_id)] == talk.taken


def test_each_message_is_sent_thirty_seconds_after_the_one_before(
    short_tmp: Path,
) -> None:
    made_up = MadeUpTrial()
    _play(short_tmp, made_up, draw_first_reply(7, STAMP))
    # The first message goes at once once the trial is quiet, and each
    # after it only once the one before ended and 30 s passed.
    assert made_up.seen == ["quiet?", "message", *["wait", "message"] * 59]
    gaps = [b - a for a, b in zip(made_up.sent_at, made_up.sent_at[1:], strict=False)]
    assert all(gap >= 30 for gap in gaps)


def test_the_first_message_waits_for_the_trial_to_be_quiet(short_tmp: Path) -> None:
    made_up = MadeUpTrial()
    made_up.quiet_after = 3
    played = _play(short_tmp, made_up, draw_first_reply(7, STAMP))
    assert made_up.seen[:5] == ["quiet?"] * 4 + ["message"]
    assert played.quiet


def test_a_trial_never_quiet_is_wrong_and_the_messages_still_go(
    short_tmp: Path,
) -> None:
    made_up = MadeUpTrial()
    made_up.quiet_after = 10_000
    plan = draw_first_reply(7, STAMP)
    played = _play(short_tmp, made_up, plan)
    assert not played.quiet and played.ended == (True,) * 60
    timed = timed_messages(plan, played, *_store(plan, dict.fromkeys(_ids(plan), 1)))
    assert first_reply_wrong(timed, played) == [
        "the trial was never quiet before the first message"
    ]


# The times.


def _event(session_id: str, seq: int, kind: str, **fields: Any) -> Event:
    return Event(
        session_id=session_id,
        seq=seq,
        pos=seq,
        event_id=event_id_for(session_id, seq),
        type=kind,
        v=1,
        payload=fields.pop("payload", {}),
        at=AT,
        run_id=fields.pop("run_id", None),
        step=None,
        duration_ms=fields.pop("duration_ms", None),
        cause=fields.pop("cause", None),
    )


def _run(
    session_id: str, start: int, line: Line, first_text_ms: int | None
) -> list[Event]:
    run_id = f"{session_id}-{start}"
    began = {"config_id": f"cfg-{session_id}", "code_revision": "abc123"}
    answered = {} if first_text_ms is None else {"first_text_ms": first_text_ms}
    cause = inbound_event_id("terminal", line.native_id)
    return [
        _event(
            session_id, start, "run_started", run_id=run_id, cause=cause, payload=began
        ),
        _event(
            session_id,
            start + 1,
            "model_request",
            run_id=run_id,
            payload={"model_name": "made-up-local"},
        ),
        _event(
            session_id,
            start + 2,
            "model_response",
            run_id=run_id,
            duration_ms=2000,
            payload=answered,
        ),
        _event(
            session_id,
            start + 3,
            "reply_ready",
            run_id=run_id,
            payload={"text": "x", "kind": "reply"},
        ),
        _event(session_id, start + 4, "run_end", run_id=run_id),
    ]


def _store(
    plan: FirstReplyPlan, text_ms: Mapping[str, int | None]
) -> tuple[dict[str, list[Event]], list[Arrival], list[Sending]]:
    # Each message of the plan, in chat `sess-<n>`, with the first text
    # time given by its id, or a run with none. A message whose id is
    # missing from `text_ms` started no run.
    events: dict[str, list[Event]] = {}
    arrivals: list[Arrival] = []
    sendings: list[Sending] = []
    for n, chat in enumerate(plan.chats):
        session_id = f"sess-{n}"
        events[session_id] = []
        for line in chat:
            arrivals.append(
                Arrival(
                    inbound_event_id("terminal", line.native_id), "terminal", "x", CAME
                )
            )
            if line.native_id not in text_ms:
                continue
            start = len(events[session_id]) + 1
            events[session_id] += _run(session_id, start, line, text_ms[line.native_id])
            out_id = out_id_for(session_id, start + 3)
            sendings.append(Sending(out_id, AT, "2026-12-05T01:00:06.000Z"))
    return events, arrivals, sendings


def _played(plan: FirstReplyPlan) -> Played:
    talks = tuple(Talk(session_id=f"sess-{n}") for n in range(len(plan.chats)))
    return Played(True, talks, (True,) * sum(len(chat) for chat in plan.chats))


def _ids(plan: FirstReplyPlan) -> list[str]:
    return [line.native_id for chat in plan.chats for line in chat]


def test_each_message_gets_its_time_in_the_plan_s_order() -> None:
    plan = draw_first_reply(5, STAMP)
    # The response ended at 01:00:05 after 2 s, so a first piece 100 ms
    # in came at 01:00:03.100, 1100 ms after the message.
    text_ms = {native_id: 100 + n for n, native_id in enumerate(_ids(plan))}
    timed = timed_messages(plan, _played(plan), *_store(plan, text_ms))
    assert [t.first_text_ms if t else None for t in timed] == [
        1100 + n for n in range(60)
    ]
    assert all(t is not None and t.shown_ms == 4000 for t in timed)
    assert first_reply_wrong(timed, _played(plan)) == []


def test_a_message_with_no_run_or_no_text_time_breaks_the_rule() -> None:
    plan = draw_first_reply(5, STAMP)
    ids = _ids(plan)
    text_ms: dict[str, int | None] = {native_id: 100 for native_id in ids}
    del text_ms[ids[3]]
    text_ms[ids[40]] = None
    timed = timed_messages(plan, _played(plan), *_store(plan, text_ms))
    assert timed[3] is None
    assert timed[40] is not None and timed[40].first_text_ms is None
    assert first_reply_wrong(timed, _played(plan)) == [
        "2 of 60 messages have no time to first reply"
    ]


def test_another_session_s_runs_are_not_read() -> None:
    plan = draw_first_reply(5, STAMP)
    events, arrivals, sendings = _store(plan, dict.fromkeys(_ids(plan), 100))
    played = _played(plan)
    whole = timed_messages(plan, played, events, arrivals, sendings)
    # The last chat's runs moved to a session the script never opened, as
    # one the `kills` session left in the store, are not the session's.
    events["sess-other"] = events.pop("sess-5")
    timed = timed_messages(plan, played, events, arrivals, sendings)
    assert timed[:50] == whole[:50]
    assert all(t is not None for t in whole[50:])
    assert timed[50:] == (None,) * 10
    assert configs_of(events, played) == [
        f"config cfg-sess-{n}, code abc123" for n in range(5)
    ]


def test_the_numbers_line_holds_the_spreads_and_the_first_apart() -> None:
    times = [
        ReplyTime(f"m{n}", CAME, "made-up-local", ms, ms + 50)
        for n, ms in enumerate([1450, *range(100, 2000, 100)])
    ]
    timed = (*times, None)
    played = Played(False, (Talk(),), (True,) * 19 + (False,))
    line = numbers_line(timed, played, ["config a, code b"])
    assert line == {
        "kind": "first_reply",
        "quiet": False,
        "messages": 21,
        "ended": 19,
        "timed": 20,
        "first_text": {"p50_ms": 1000, "p95_ms": 1800, "largest_ms": 1900},
        "shown": {"p50_ms": 1050, "p95_ms": 1850, "largest_ms": 1950},
        "first_ms": 1450,
        "models": ["made-up-local"],
        "configs": ["config a, code b"],
    }
    assert REPLY not in json.dumps(line)


def test_no_time_at_all_gives_no_spread() -> None:
    played = Played(True, (), (False, False))
    line = numbers_line((None, None), played, [])
    assert (line["first_text"], line["shown"], line["first_ms"]) == (None, None, None)
    assert first_reply_wrong((None, None), played) == [
        "2 of 2 messages have no time to first reply"
    ]


# The command.


@pytest.fixture
def store(short_tmp: Path) -> Path:
    # Where the trial's settings put the store once HOME is `short_tmp`.
    folder = short_tmp / ".lamplighter-trial"
    folder.mkdir()
    return folder


def _on_made_up_mac(
    store: Path, monkeypatch: pytest.MonkeyPatch, plan: FirstReplyPlan
) -> list[list[str]]:
    # No instance of yours in the way, the trial up at once, and a store
    # where every message has its time. Each command run is written down.
    ran: list[list[str]] = []

    def run(line: Sequence[str], seconds: float) -> Ran:
        ran.append(list(line))
        return Ran(0, "")

    async def nothing_open(*_: object) -> None:
        return None

    def up(*_: object) -> bool:
        return True

    def drawn(*_: object) -> FirstReplyPlan:
        return plan

    monkeypatch.setenv("HOME", str(store.parent))
    monkeypatch.setattr(trial_main, "run_command", run)
    monkeypatch.setattr(trial_main, "your_instance_in_the_way", nothing_open)
    monkeypatch.setattr(trial_main, "_installed_and_up", up)
    monkeypatch.setattr(trial_main, "draw_first_reply", drawn)
    monkeypatch.setattr(
        trial_main, "in_use_wrong", in_use_of(trial_main.LOCAL_SETTINGS)
    )
    _store_reads(monkeypatch, _store(plan, dict.fromkeys(_ids(plan), 50)))
    return ran


def _store_reads(monkeypatch: pytest.MonkeyPatch, store: Any) -> None:
    def read(_: object) -> Any:
        return store

    monkeypatch.setattr(trial_main, "read_store", read)


def _report(store: Path) -> list[dict[str, Any]]:
    (report,) = (store / "reports").iterdir()
    assert report.name.startswith("first-reply-")
    return [json.loads(line) for line in report.read_text().splitlines()]


def test_the_command_times_each_message_then_reports_and_passes(
    store: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    plan = draw_first_reply(9, STAMP)
    ran = _on_made_up_mac(store, monkeypatch, plan)

    async def play(trial: Trial, given: FirstReplyPlan) -> Played:
        assert given == plan
        return _played(plan)

    # A jobs file a `kills` session killed part way left is gone before
    # the install, so no job shares the model with the messages.
    (store / "jobs.toml").write_text("made-up\n")

    def up(*_: object) -> bool:
        return not (store / "jobs.toml").exists()

    monkeypatch.setattr(trial_main, "_installed_and_up", up)
    monkeypatch.setattr(trial_main, "play_first_reply", play)
    assert trial_main.main(["first-reply", "--seed", "9"]) == 0
    settings = str(trial_main.LOCAL_SETTINGS)
    assert ran == [["lamplighter", "--config", settings, "service", "stop"]]
    lines = _report(store)
    assert lines[0] == {"seed": 9, "messages": 60}
    assert lines[1] == {"stopped": True}
    assert lines[2]["kind"] == "first_reply" and lines[2]["timed"] == 60
    assert lines[-1] == {"passed": True}
    texts = [line.text for chat in plan.chats for line in chat]
    assert not any(text in json.dumps(lines) for text in texts)
    printed = capsys.readouterr().out
    assert "Time to first reply on made-up-local: 60 replies" in printed


def test_the_trial_is_stopped_when_the_session_stops_part_way(
    store: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = _on_made_up_mac(store, monkeypatch, draw_first_reply(9, STAMP))

    async def stopped(*_: object) -> Played:
        raise KeyboardInterrupt

    monkeypatch.setattr(trial_main, "play_first_reply", stopped)
    with pytest.raises(KeyboardInterrupt):
        trial_main.main(["first-reply"])
    assert [line[-1] for line in ran] == ["stop"]
    assert _report(store)[-1] == {"stopped": True}


def test_a_message_with_no_time_fails_the_command(
    store: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    plan = draw_first_reply(9, STAMP)
    _on_made_up_mac(store, monkeypatch, plan)
    first = plan.chats[0][0].native_id
    _store_reads(monkeypatch, _store(plan, {i: 50 for i in _ids(plan) if i != first}))

    async def play(*_: object) -> Played:
        return _played(plan)

    monkeypatch.setattr(trial_main, "play_first_reply", play)
    assert trial_main.main(["first-reply"]) == 1
    assert (
        "FAIL  1 of 60 messages have no time to first reply" in capsys.readouterr().out
    )
    assert _report(store)[-1] == {"passed": False}


def test_a_run_open_on_your_own_instance_stops_the_command_before_the_install(
    store: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _on_made_up_mac(store, monkeypatch, draw_first_reply(9, STAMP))

    async def in_the_way(*_: object) -> str:
        return "Your own instance has a run open."

    async def never(*_: object) -> Played:
        raise AssertionError("the session began")

    monkeypatch.setattr(trial_main, "your_instance_in_the_way", in_the_way)
    monkeypatch.setattr(trial_main, "play_first_reply", never)
    assert trial_main.main(["first-reply"]) == 1
    assert "Your own instance has a run open." in capsys.readouterr().out
    assert ran == []
    assert not (store / "reports").exists()
