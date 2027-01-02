"""You read and change your own settings, through the act runner."""

import asyncio
import dataclasses
from collections.abc import Coroutine
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any, Protocol, cast

import pytest

from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.adapters.in_memory import InMemoryEventLog, InMemoryInbox
from lamplighter.adapters.sqlite import SqliteActStore
from lamplighter.app.link import (
    ACTS,
    MARKS,
    ActRunner,
    LinkContext,
    RunnerParts,
    SignalHub,
)
from lamplighter.app.link.marks import marks_of
from lamplighter.app.link.settings import settings_get, settings_mark
from lamplighter.app.owner import Owner
from lamplighter.core.harness_texts import AUTHENTICATION_ASKED
from lamplighter.core.link import LEVELS, Challenges
from lamplighter.ports import Failure, SavedAct
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    Authentication,
    Confirm,
    PermissionMode,
    PresenceProof,
    SettingsGetParams,
    SettingsGetReturns,
    SettingsSetParams,
    Status,
)
from tests.fake_clock import FakeClock
from tests.link.feeds import quiet_feed
from tests.link.no_operations import no_long_work
from tests.link.outbox_parts import outbox_parts
from tests.link.settings_kit import KeptSettings, settings_parts
from tests.sqlite.helpers import opened

LIMIT = 200_000
CLIENT = "Made-up Mac app"
YOURS = Owner(zone="Europe/Lisbon", default_mode="ask")


class NoteFails(SqliteActStore):
    """The SQLite act store, whose next note a test can make fail."""

    fail_next = False

    async def note(self, act: SavedAct) -> int | Failure:
        """Fail once when asked, as a kill after the write would leave it."""
        if self.fail_next:
            self.fail_next = False
            return Failure(
                kind="unavailable", effect="none", message="made up", source="t"
            )
        return await super().note(act)


async def _no_status() -> Status | Failure:
    raise AssertionError("the settings read no status")


@dataclass
class Bench:
    """Your settings held in memory, the runner with the link's acts, and the writes."""

    context: LinkContext
    runner: ActRunner
    kept: KeptSettings
    acts: "NoteFails"
    lock: asyncio.Lock
    requests: list[int]

    def get(self) -> SettingsGetReturns:
        found = run(settings_get(self.context, SettingsGetParams()))
        assert isinstance(found, SettingsGetReturns), found
        return found

    def set(
        self, confirm: Confirm | None = None, rev: str | None = None, **given: Any
    ) -> object:
        """Ask for a change of the settings `given`, as you saw them at `rev`."""
        self.requests[0] += 1
        params = SettingsSetParams(
            rev=self.get().rev if rev is None else rev,
            request_id=f"req-{self.requests[0]}",
            confirm=confirm,
            **given,
        )
        return run(self.runner.run("settings.set", params, CLIENT))

    def held(self) -> Owner:
        return self.context.settings.held.get()


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


class Make(Protocol):
    """Makes a bench on your settings, as a test needs it."""

    def __call__(
        self,
        owner: Owner = YOURS,
        trace_setting: str = "http://127.0.0.1:6006",
        shares_viewer: bool = False,
        safe: bool = False,
    ) -> Bench: ...


@pytest.fixture
def bench(tmp_path: Path) -> Make:
    """Give what makes a bench whose act store is a file in the test's folder."""
    return partial(settings_bench, tmp_path / "acts.db")


def settings_bench(
    store: Path,
    owner: Owner = YOURS,
    trace_setting: str = "http://127.0.0.1:6006",
    shares_viewer: bool = False,
    safe: bool = False,
) -> Bench:
    clock = FakeClock()
    log = InMemoryEventLog({}, LIMIT)
    kept = KeptSettings()
    hub = SignalHub()
    context = LinkContext(
        log=log,
        status=_no_status,
        inbox=InMemoryInbox(LIMIT),
        feed=quiet_feed(log),
        signals=hub,
        ahead=lambda: {},
        **vars(outbox_parts(log, clock)),
        settings=settings_parts(kept, owner, trace_setting, shares_viewer),
        operations=no_long_work(hub),
    )
    acts = NoteFails(opened(store), clock, LIMIT)
    lock = asyncio.Lock()
    parts = RunnerParts(
        acts=acts,
        challenges=Challenges(clock, CountingIds("ch")),
        clock=clock,
        safe=safe,
        reading=lambda: False,
        saved=lambda: None,
        lock=lock,
        ids=CountingIds("op"),
    )
    runner = ActRunner(context, parts, ACTS, LEVELS)
    return Bench(context, runner, kept, acts, lock, [0])


def _answer(found: object) -> JsonObject:
    assert isinstance(found, dict), found
    settings = cast(JsonObject, found)["settings"]
    assert isinstance(settings, dict), settings
    return settings


def _refused(found: object, reason: str) -> Refusal:
    assert isinstance(found, Refusal), found
    assert found.reason == reason, found
    return found


def _asked(found: object, level: str) -> tuple[Confirm, list[str]]:
    refused = _refused(found, "confirmation_needed")
    challenge = refused.challenge
    assert challenge is not None and challenge.level == level, challenge
    lines = [line.text for line in challenge.statement]
    return Confirm(challenge=challenge.id), lines


# Reading them.


def test_your_settings_are_given_with_the_trace_port_in_force(bench: Make) -> None:
    found = bench().get()
    settings = found.settings
    assert (settings.zone, settings.default_mode) == ("Europe/Lisbon", "ask")
    assert (settings.notices_to_phone, settings.day_follows_zone) == (True, False)
    # No port of yours: the settings file's.
    assert (settings.trace_port, settings.trace_viewer_up) == (6006, True)
    assert found.rev == settings_mark(YOURS, None)


def test_the_settings_collection_s_mark_is_the_one_settings_get_gives(
    bench: Make,
) -> None:
    made = bench()
    # A collection whose capability registered no mark is left out.
    unmarked = {name: mark for name, mark in MARKS.items() if name != "experiments"}
    context = dataclasses.replace(made.context, marks=unmarked)
    found = asyncio.run(marks_of(context, ["settings", "experiments"]))
    assert found == {"settings": made.get().rev}


def test_with_traces_off_this_mac_there_is_no_trace_port(bench: Make) -> None:
    found = bench(trace_setting="https://traces.example:7003").get()
    assert found.settings.trace_port is None


def test_the_mark_moves_with_every_setting() -> None:
    marks = {
        settings_mark(owner, None)
        for owner in (
            YOURS,
            Owner(zone="Asia/Tokyo", default_mode="ask"),
            Owner(zone="Europe/Lisbon", default_mode="auto"),
            Owner(zone="Europe/Lisbon", default_mode="ask", notices_to_phone=False),
            Owner(zone="Europe/Lisbon", default_mode="ask", trace_port=7007),
            Owner(zone="Europe/Lisbon", default_mode="ask", day_follows_zone=True),
            Owner(zone="Europe/Lisbon", default_mode="ask", stay_awake=True),
            Owner(zone="Europe/Lisbon", default_mode="ask", authentication="all"),
            Owner(zone="Europe/Lisbon", default_mode="ask", default_thinking="deep"),
            Owner(zone="Europe/Lisbon", default_mode="ask", default_answers="short"),
        )
    }
    assert len(marks) == 10


@pytest.mark.parametrize(
    "versions",
    [
        {"draft": {"policy": {"approval_minutes": 45}, "instructions": None}},
        {"draft": {"policy": {}, "instructions": "Be brief."}},
        {"draft": {"policy": {}, "instructions": None}, "in_use": "a" * 64},
        {"draft": {"problem": "The settings file does not read."}},
    ],
)
def test_the_mark_moves_with_what_the_page_shows_of_your_versions(
    bench: Make, versions: JsonValue
) -> None:
    made = bench()
    made.kept.versions = {"draft": {"policy": {}, "instructions": None}}
    before = made.get().rev
    made.kept.versions = versions
    assert made.get().rev != before
    assert made.get().rev == settings_mark(YOURS, versions)


def test_a_change_from_a_page_whose_draft_moved_since_is_refused(
    bench: Make,
) -> None:
    made = bench()
    old = made.get().rev
    made.kept.versions = {"draft": {"policy": {}, "instructions": "Be brief."}}
    _refused(made.set(rev=old, notices_to_phone=False), "changed_since_shown")
    assert made.kept.written == []


def test_versions_that_do_not_read_are_a_failure_of_every_settings_call(
    bench: Make,
) -> None:
    made = bench()
    made.kept.versions_fail = Failure(
        kind="unavailable", effect="none", message="made up", source="test"
    )
    context = dataclasses.replace(made.context, marks=MARKS)
    assert run(settings_get(context, SettingsGetParams())) == made.kept.versions_fail
    assert run(marks_of(context, ["settings"])) == made.kept.versions_fail
    found = made.set(rev="any", zone="Asia/Tokyo")
    assert found == made.kept.versions_fail
    assert made.kept.written == []


# Changing them.


def test_a_change_is_a_press_done_at_once_written_and_held(bench: Make) -> None:
    # A press here is the request itself: no challenge is sent.
    made = bench()
    settings = _answer(made.set(zone="Asia/Tokyo"))
    assert settings["zone"] == "Asia/Tokyo"
    assert made.held().zone == "Asia/Tokyo"
    assert made.kept.written == [made.held()]


def test_only_the_fields_given_change(bench: Make) -> None:
    made = bench(Owner(telegram_user_id=7, zone="Europe/Lisbon"))
    _answer(made.set(notices_to_phone=False))
    assert made.held() == Owner(
        telegram_user_id=7, zone="Europe/Lisbon", notices_to_phone=False
    )


def test_each_change_has_its_own_line(bench: Make) -> None:
    # The lines show in the challenge a looser default mode asks for.
    made = bench()
    found = made.set(
        default_mode="auto",
        default_thinking="deep",
        default_answers="explain",
        notices_to_phone=False,
        day_follows_zone=True,
        stay_awake=True,
        trace_port=7007,
    )
    _, lines = _asked(found, "strong")
    assert lines == [
        "New chats start in Auto rather than Ask.",
        "Thinking in new chats changes to Deep.",
        "Answers in new chats change to Explain.",
        "Notices that need you are no longer copied to your phone.",
        "The trace viewer moves from port 6006 to port 7007.",
        "The spending day turns at your midnight.",
        "This Mac does not sleep while it is on power, so jobs run on time.",
    ]


def test_how_new_chats_answer_is_set_at_a_press(bench: Make) -> None:
    made = bench()
    settings = _answer(made.set(default_thinking="quick", default_answers="short"))
    assert (settings["default_thinking"], settings["default_answers"]) == (
        "quick",
        "short",
    )
    assert (made.held().default_thinking, made.held().default_answers) == (
        "quick",
        "short",
    )


def test_a_looser_default_mode_asks_for_presence(bench: Make) -> None:
    made = bench()
    pressed, lines = _asked(made.set(default_mode="auto"), "strong")
    assert lines == ["New chats start in Auto rather than Ask."]
    _refused(made.set(pressed, default_mode="auto"), "proof_refused")
    assert made.held().default_mode == "ask"
    shown = Confirm(challenge=pressed.challenge, proof=PresenceProof(by="touch_id"))
    assert _answer(made.set(shown, default_mode="auto"))["default_mode"] == "auto"


@pytest.mark.parametrize(
    ("before", "after"),
    [("all", "sensitive"), ("all", "never"), ("sensitive", "never")],
)
def test_asking_you_to_authenticate_less_often_takes_your_presence(
    bench: Make, before: Authentication, after: Authentication
) -> None:
    made = bench(Owner(authentication=before))
    pressed, lines = _asked(made.set(authentication=after), "strong")
    assert lines == [AUTHENTICATION_ASKED[after]]
    _refused(made.set(pressed, authentication=after), "proof_refused")
    assert made.held().authentication == before
    shown = Confirm(challenge=pressed.challenge, proof=PresenceProof(by="touch_id"))
    assert _answer(made.set(shown, authentication=after))["authentication"] == after


@pytest.mark.parametrize(
    ("before", "after"),
    [("never", "sensitive"), ("never", "all"), ("sensitive", "all")],
)
def test_asking_you_to_authenticate_more_often_is_done_at_once(
    bench: Make, before: Authentication, after: Authentication
) -> None:
    made = bench(Owner(authentication=before))
    assert _answer(made.set(authentication=after))["authentication"] == after
    assert made.held().authentication == after


def test_a_tighter_default_mode_is_done_at_once(bench: Make) -> None:
    made = bench()
    to: PermissionMode = "read_only"
    assert _answer(made.set(default_mode=to))["default_mode"] == "read_only"
    assert made.held().default_mode == "read_only"


def test_settings_already_as_asked_change_nothing_and_ask_nothing(bench: Make) -> None:
    made = bench()
    # A mark from before is no matter: nothing would change.
    settings = _answer(made.set(rev="an-old-mark", zone="Europe/Lisbon"))
    assert settings["zone"] == "Europe/Lisbon"
    assert made.held() == YOURS


def test_a_change_from_settings_you_did_not_see_is_refused(bench: Make) -> None:
    made = bench()
    old = made.get().rev
    made.context.settings.held.put(Owner(zone="Asia/Tokyo"))
    _refused(made.set(rev=old, notices_to_phone=False), "changed_since_shown")
    assert made.kept.written == []


def test_staying_awake_is_set_at_once_and_told_once_saved(bench: Make) -> None:
    made = bench()
    assert not made.get().settings.stay_awake
    assert _answer(made.set(stay_awake=True))["stay_awake"]
    assert made.context.settings.held.get().stay_awake
    assert made.kept.told == 1


def test_a_repeat_of_the_request_writes_nothing_again(bench: Make) -> None:
    made = bench()
    params = SettingsSetParams(
        day_follows_zone=True, rev=made.get().rev, request_id="req-once"
    )
    first = run(made.runner.run("settings.set", params, CLIENT))
    again = run(made.runner.run("settings.set", params, CLIENT))
    assert first == again
    assert len(made.kept.written) == 1


def test_a_drive_that_refuses_the_file_leaves_the_settings_held(bench: Make) -> None:
    made = bench()
    made.kept.refuse = Failure(
        kind="unavailable", effect="none", message="made up", source="test"
    )
    assert isinstance(made.set(zone="Asia/Tokyo"), Failure)
    assert made.held() == YOURS


# The trace port.


def test_a_new_trace_port_starts_the_viewer_again(bench: Make) -> None:
    made = bench()
    settings = _answer(made.set(trace_port=7007))
    assert settings["trace_port"] == 7007
    assert made.held().trace_port == 7007
    assert made.kept.restarts == 1


def test_the_port_the_viewer_is_on_already_changes_nothing_but_starts_it(
    bench: Make,
) -> None:
    # A repeat after a kill between the change and the start finds the
    # port in force, and still starts the viewer on it.
    made = bench()
    assert _answer(made.set(trace_port=6006))["trace_port"] == 6006
    assert made.kept.restarts == 1
    # The settings file's port is not pinned as yours.
    assert made.held() == YOURS


def test_a_port_out_of_range_is_refused(bench: Make) -> None:
    for port in (0, 65_536):
        _refused(bench().set(trace_port=port), "bad_setting")


def test_a_trace_port_with_traces_off_this_mac_is_refused(bench: Make) -> None:
    made = bench(trace_setting="https://traces.example:7003")
    _refused(made.set(trace_port=7007), "bad_setting")


def test_a_trace_port_on_an_instance_that_shares_the_viewer_is_refused(
    bench: Make,
) -> None:
    _refused(bench(shares_viewer=True).set(trace_port=7007), "bad_setting")


def test_a_zone_that_is_no_zone_is_refused(bench: Make) -> None:
    made = bench()
    _refused(made.set(zone="Mars/Olympus"), "bad_setting")
    _refused(made.set(zone="localtime"), "bad_setting")
    assert made.held() == YOURS


def test_a_repeat_gives_the_settings_as_they_are_now(bench: Make) -> None:
    made = bench()
    params = SettingsSetParams(
        zone="Asia/Tokyo", rev=made.get().rev, request_id="req-lost"
    )
    run(made.runner.run("settings.set", params, CLIENT))
    # Changed again from another client before the first one repeats.
    made.context.settings.held.put(Owner(zone="Europe/Lisbon"))
    made.kept.up = False
    again = _answer(run(made.runner.run("settings.set", params, CLIENT)))
    assert (again["zone"], again["trace_viewer_up"]) == ("Europe/Lisbon", False)
    assert len(made.kept.written) == 1


def test_a_write_whose_note_failed_is_made_again_by_its_repeat(bench: Make) -> None:
    made = bench()
    params = SettingsSetParams(
        trace_port=7007, rev=made.get().rev, request_id="req-cut"
    )
    made.acts.fail_next = True
    first = run(made.runner.run("settings.set", params, CLIENT))
    assert isinstance(first, Failure) and first.effect == "done", first
    # The repeat finds the port in force, asks nothing, and starts the
    # viewer on it, as a kill between the change and the start needs.
    again = _answer(run(made.runner.run("settings.set", params, CLIENT)))
    assert again["trace_port"] == 7007
    assert made.held().trace_port == 7007
    assert made.kept.restarts == 1


def test_the_viewer_is_started_and_asked_with_the_act_lock_free(bench: Make) -> None:
    # Each waits on another program, so no other act or notice waits on it.
    made = bench()
    made.kept.lock = made.lock
    _answer(made.set(trace_port=7007))
    assert made.kept.restarts == 1
    assert made.kept.locked_when_asked and not any(made.kept.locked_when_asked)


def test_settings_change_in_safe_mode(bench: Make) -> None:
    made = bench(safe=True)
    assert _answer(made.set(day_follows_zone=True))["day_follows_zone"]
