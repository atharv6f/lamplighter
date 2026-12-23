"""The Mac checks of a secret taken up and of the memory test judge what they see."""

import asyncio
import dataclasses
from pathlib import Path

from lamplighter.adapters import FakeSecrets
from lamplighter.adapters.git_remote import GIT_TOKEN_NAME
from lamplighter.adapters.owner_socket_client import OwnerSocketClient
from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.adapters.redacting import Redaction
from lamplighter.app.config import load_config
from lamplighter.app.link import LinkWiring
from lamplighter.app.link.wire_secrets import wire_secrets
from lamplighter.app.service import run_service
from lamplighter.core.event_types import SPEND_NOTED, TOOL_RESULT
from lamplighter.ports import Event, JsonObject, Secret
from lamplighter.ports.owner_records import LinkHelloReturns
from scripts.measure.memory_test_run import (
    CAP_DOLLARS,
    QUESTIONS,
    capped_settings_at,
    judged_test,
    noted_spend,
)
from scripts.measure.secret_took import (
    NOTE_START,
    PLACEHOLDER,
    judged_sessions,
    made_up_token,
    token_set,
    took,
    trial_settings,
)
from tests.account_kit import no_providers
from tests.owner_link.greeted import HELLO
from tests.service_kit import ended, served, stop_politely, until

VALUE = "made-up-git-token-0123"
AT = "2026-12-18T07:00:00Z"


def _event(kind: str, payload: JsonObject, seq: int = 1) -> Event:
    return Event(
        session_id="made-up-session",
        seq=seq,
        pos=seq,
        event_id=f"made-up-{seq}",
        type=kind,
        v=1,
        payload=payload,
        at=AT,
        run_id="made-up-run",
        step=1,
        duration_ms=None,
        cause=None,
    )


def test_the_trial_settings_name_the_trial_and_keep_the_folders_their_own(
    tmp_path: Path,
) -> None:
    own = trial_settings(tmp_path)
    config = load_config(own.settings)
    assert config.service.instance == "trial"
    assert Path(config.store.dir) == own.store


def test_the_memory_test_settings_cap_the_day_at_the_measurement_s(
    tmp_path: Path,
) -> None:
    config = load_config(capped_settings_at(tmp_path, CAP_DOLLARS).settings)
    assert config.service.daily_dollars == CAP_DOLLARS


def test_each_made_up_token_is_new() -> None:
    assert made_up_token() != made_up_token()


# What reading the note gives before the took, and after it.
RAW = f"{NOTE_START}\nThe token is {VALUE}\n"
SCRUBBED = f"{NOTE_START}\nThe token is {PLACEHOLDER}github_git>\n"


def _read(output: str) -> list[Event]:
    return [_event(TOOL_RESULT, {"output": output})]


def test_the_value_before_the_took_and_only_its_placeholder_after_pass() -> None:
    assert judged_sessions(_read(RAW), _read(SCRUBBED), VALUE)[1]


def test_the_value_after_the_took_fails() -> None:
    after = [*_read(SCRUBBED), _event("assistant_message", {"text": VALUE}, seq=2)]
    assert not judged_sessions(_read(RAW), after, VALUE)[1]


def test_a_value_scrubbed_before_the_took_fails() -> None:
    # The service would have known it already, so the took showed nothing.
    assert not judged_sessions(_read(SCRUBBED), _read(SCRUBBED), VALUE)[1]


def test_no_placeholder_after_the_took_fails() -> None:
    # The note was read, but nothing shows the scrub at work.
    after = _read(f"{NOTE_START}\nThe token is gone\n")
    assert not judged_sessions(_read(RAW), after, VALUE)[1]


def test_chats_that_never_saved_the_note_s_text_fail() -> None:
    # A count alone, as `wc -l` gives: nothing shows whether a scrub ran,
    # even with the value and its placeholder elsewhere in the chats.
    before = [*_read("2 note.txt"), _event("user_message", {"text": VALUE}, seq=2)]
    after = [*_read("2 note.txt"), _event("user_message", {"text": PLACEHOLDER}, seq=2)]
    judged = judged_sessions(before, after, VALUE)
    assert not judged[1] and "note's text False" in judged[0]


def _spends(runs: int, priced: int, unpriced: int) -> list[Event]:
    notes = [
        _event(SPEND_NOTED, {"micro_dollars": 5_000, "runs": 1, "by": "memory.test"})
        for _ in range(priced)
    ]
    notes += [
        _event(SPEND_NOTED, {"micro_dollars": None, "runs": 0, "by": "memory.test"})
        for _ in range(unpriced)
    ]
    notes += [
        _event(SPEND_NOTED, {"micro_dollars": None, "runs": 1, "by": "memory.test"})
        for _ in range(runs - priced)
    ]
    notes.append(_event("service_started", {}))
    return notes


def test_the_spend_noted_counts_runs_dollars_and_notes_with_no_price() -> None:
    assert noted_spend(_spends(runs=80, priced=78, unpriced=1)) == (80, 390_000, 3)


def _result(right_with: int, right_without: int) -> JsonObject:
    return {
        "questions": QUESTIONS,
        "right_with": right_with,
        "right_without": right_without,
        "from_own_facts": False,
        "model": "claude-made-up",
        "ran_at": AT,
    }


def test_a_test_done_with_memory_helping_and_every_run_noted_passes() -> None:
    assert judged_test("done", _result(40, 5), (80, 450_000, 0))[1]


def test_a_test_that_stopped_or_did_not_help_or_missed_runs_fails() -> None:
    result = _result(40, 5)
    assert not judged_test("failed", result, (80, 450_000, 0))[1]
    assert not judged_test("done", _result(5, 5), (80, 0, 0))[1]
    assert not judged_test("done", result, (79, 450_000, 0))[1]
    assert not judged_test("done", result, (80, 2_000_001, 0))[1]
    assert not judged_test("done", None, (80, 450_000, 0))[1]


def _no_hit(store: str, name: str) -> None:
    raise AssertionError(f"a secret {name} reached the {store}")


def test_the_steps_ask_the_running_service_and_see_the_token_come_and_go(
    short_tmp: Path,
) -> None:
    keychain = FakeSecrets({})

    async def scene() -> tuple[bool, bool, bool, bool, int]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        socket = made.folder / SOCKET_FILE
        await until(socket.exists, "open its socket")
        link = OwnerSocketClient(socket)
        assert isinstance(await link.hello(HELLO), LinkHelloReturns)
        at_start = await token_set(link)
        keychain.put(GIT_TOKEN_NAME, Secret(GIT_TOKEN_NAME, VALUE))
        after_put = await took(link, "made-up-put")
        listed = await token_set(link)
        keychain.remove(GIT_TOKEN_NAME)
        after_remove = await took(link, "made-up-remove")
        await link.close()
        stop_politely()
        return at_start, after_put, listed, after_remove, await ended(running)

    # A scrub of its own, since the took teaches it the made-up value.
    made = served(short_tmp, redaction=Redaction((), _no_hit))
    wiring = LinkWiring(made.folder / "settings.toml", (wire_secrets,), no_providers())
    made.parts = dataclasses.replace(made.parts, wiring=wiring, secrets=keychain)
    assert asyncio.run(scene()) == (False, True, True, False, 0)
