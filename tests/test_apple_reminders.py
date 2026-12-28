"""How the small app for Reminders is asked, and how its failures come back."""

import asyncio
import json
from pathlib import Path
from sys import executable

import pytest

from lamplighter.adapters import AppleReminders, SystemClock
from lamplighter.ports import Failure
from tests.contract.test_reminders import DENTIST
from tests.made_up_reminders import HELPER, MadeUpLists


def says(answer: str) -> str:
    return json.dumps({"answer": answer})


@pytest.mark.parametrize("answer", ["not_allowed", "not_answered", "no_list"])
def test_what_only_the_person_can_mend_changed_nothing(
    tmp_path: Path, answer: str
) -> None:
    lists = MadeUpLists(tmp_path)
    lists.set(says=says(answer))
    got = asyncio.run(lists.reminders(SystemClock()).add(DENTIST))
    assert isinstance(got, Failure)
    assert (got.kind, got.effect) == ("needs_user", "none")
    assert "dentist" not in got.message


@pytest.mark.parametrize("said", ["", "Killed: 9", "[]", '{"answer": 7}'])
def test_an_add_with_no_answer_may_have_happened(tmp_path: Path, said: str) -> None:
    lists = MadeUpLists(tmp_path)
    lists.set(says=said)
    reminders = lists.reminders(SystemClock())
    added, found = asyncio.run(reminders.add(DENTIST)), asyncio.run(reminders.has("k"))
    assert isinstance(added, Failure) and isinstance(found, Failure)
    assert (added.effect, found.effect) == ("unknown", "none")


def test_an_add_past_its_time_may_have_happened(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("lamplighter.adapters.apple_reminders._SECONDS", 0.2)
    hangs = (executable, "-c", "import time; time.sleep(60)")
    reminders = AppleReminders(HELPER, SystemClock(), hangs)
    added, found = asyncio.run(reminders.add(DENTIST)), asyncio.run(reminders.has("k"))
    assert isinstance(added, Failure) and isinstance(found, Failure)
    assert (added.effect, found.effect) == ("unknown", "none")


def test_an_app_that_does_not_open_changed_nothing(tmp_path: Path) -> None:
    lists = MadeUpLists(tmp_path)
    lists.set(says="", code=1)
    got = asyncio.run(lists.reminders(SystemClock()).add(DENTIST))
    assert isinstance(got, Failure)
    assert (got.kind, got.effect) == ("unavailable", "none")


def test_the_words_are_in_a_file_that_is_gone_after_the_call(tmp_path: Path) -> None:
    lists = MadeUpLists(tmp_path)
    asyncio.run(lists.reminders(SystemClock()).add(DENTIST))
    (request,) = lists.asked()
    assert request["title"] == "Call the dentist"
    assert not Path(str(request["folder"])).exists()


def test_a_call_that_is_cancelled_takes_its_request_back(tmp_path: Path) -> None:
    seen = tmp_path / "request-folder"
    hangs = (
        "import pathlib, sys, time\n"
        f"pathlib.Path({str(seen)!r}).write_text(sys.argv[2])\n"
        "time.sleep(60)"
    )
    reminders = AppleReminders(HELPER, SystemClock(), (executable, "-c", hangs))

    async def scenario() -> None:
        call = asyncio.ensure_future(reminders.add(DENTIST))
        while not (seen.exists() and seen.read_text()):
            await asyncio.sleep(0.02)
        call.cancel()
        with pytest.raises(asyncio.CancelledError):
            await call

    asyncio.run(asyncio.wait_for(scenario(), 20))
    assert not Path(seen.read_text()).parent.exists()
