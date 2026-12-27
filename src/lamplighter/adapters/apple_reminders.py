"""Your reminders in Apple's Reminders, reached through a small app. A Reminders.

macOS lets a program into Reminders by the app it belongs to, and asks you
once for each app. The service is a Python program and belongs to none, so
the small app inside Lamplighter's own does the work. It is opened as you
would open an app, so that macOS asks about it, by its name, and not about
Python. What it is to do goes in a file and its answer comes back in one.
"""

import asyncio
import dataclasses
import json
import tempfile
from collections.abc import Sequence
from datetime import timedelta
from pathlib import Path
from typing import Literal, cast

from lamplighter.adapters.own_process import run_own
from lamplighter.ports import Clock, Failure, JsonObject, Reminder, utc_text

# Where the small app lies in the Mac app that holds it.
HELPER = Path("Contents") / "Helpers" / "Lamplighter Reminders.app"
_SOURCE = "Reminders/apple"
# How long the small app waits for you to answer the Mac's question. It adds
# nothing once this is over.
_HELPER_SECONDS = 50
# The time to open it and to save, on top of that.
_SECONDS = _HELPER_SECONDS + 15
# `-n` opens one more for each call, `-g` leaves your own window in front, and
# `-W` waits until it has ended.
_OPEN = ("/usr/bin/open", "-n", "-g", "-W")

NOT_ALLOWED = (
    "Lamplighter may not use Reminders. The person allows it in System Settings,"
    " under Privacy & Security, Reminders."
)
NOT_ANSWERED = (
    "The Mac asks the person whether Lamplighter may use Reminders, and they have"
    " not answered yet. Nothing was added. Once they allow it, try again."
)
NO_LIST = "Reminders has no list to put it in. The person makes one in Reminders."
NO_LIST_HERE = (
    "This chat is private, and Reminders has no list that stays on this Mac. Nothing"
    " was added."
)
# What the small app says when it did not do what was asked, and did nothing.
_REFUSALS: dict[str, tuple[Literal["needs_user", "denied"], str]] = {
    "not_allowed": ("needs_user", NOT_ALLOWED),
    "not_answered": ("needs_user", NOT_ANSWERED),
    "no_list": ("needs_user", NO_LIST),
    "no_list_here": ("denied", NO_LIST_HERE),
}


class AppleReminders:
    """Asks the small app at `helper` for each thing. Satisfies Reminders.

    `opener` is for tests only: a program that takes what `open` takes and
    answers as the small app does.
    """

    def __init__(
        self, helper: Path, clock: Clock, opener: Sequence[str] = _OPEN
    ) -> None:
        """Keep where the small app is."""
        self._helper = helper
        self._clock = clock
        self._opener = opener

    async def add(self, reminder: Reminder) -> Failure | None:
        """Have the reminder added, or say why it was not."""
        fields = cast(JsonObject, dataclasses.asdict(reminder))
        said = await self._asked("add", fields)
        return said if isinstance(said, Failure) else None

    async def has(self, key: str) -> bool | Failure:
        """Have the reminder of this key looked for."""
        said = await self._asked("find", {"key": key})
        return said if isinstance(said, Failure) else said == "here"

    async def remove(self, key: str) -> bool | Failure:
        """Have the reminder of this key removed."""
        said = await self._asked("remove", {"key": key})
        return said if isinstance(said, Failure) else said == "removed"

    async def _asked(self, what: str, fields: JsonObject) -> str | Failure:
        # The folder is only yours to read, and holds the words of the
        # reminder no longer than the call takes. The small app saves nothing
        # once it is gone, so a call that was cancelled adds nothing later.
        with tempfile.TemporaryDirectory(prefix="lamplighter-reminder-") as folder:
            request, answer = Path(folder) / "request", Path(folder) / "answer"
            until = self._clock.now() + timedelta(seconds=_HELPER_SECONDS)
            asked = {
                "v": 1,
                "do": what,
                "until": utc_text(until),
                "folder": folder,
                **fields,
            }
            await asyncio.to_thread(_write_both, request, json.dumps(asked), answer)
            ended = await run_own(
                [
                    *self._opener,
                    "--stdin",
                    str(request),
                    "--stdout",
                    str(answer),
                    str(self._helper),
                ],
                {},
                _SECONDS,
                "Lamplighter's app for Reminders",
                source=_SOURCE,
            )
            said = await asyncio.to_thread(answer.read_bytes)
        changes = what != "find"
        if isinstance(ended, Failure):
            # Past its time it may have saved all the same.
            return dataclasses.replace(ended, effect="unknown") if changes else ended
        if ended.code != 0 and not said:
            return _unavailable(f"it did not open ({ended.error_line()})", "none")
        return _read(said, changes)


def _write_both(request: Path, text: str, answer: Path) -> None:
    request.write_text(text, encoding="utf-8")
    # `open` appends to a file that is there.
    answer.touch()


def _read(said: bytes, changes: bool) -> str | Failure:
    # The small app's one answer, or the failure it stands for.
    answer = _answer_in(said)
    if answer is None:
        why = "its answer could not be read"
        return _unavailable(why, "unknown" if changes else "none")
    if answer in _REFUSALS:
        kind, message = _REFUSALS[answer]
        return Failure(kind, "none", message, _SOURCE)
    if answer == "failed":
        return _unavailable("Reminders did not save the change", "none")
    return answer


def _answer_in(said: bytes) -> str | None:
    try:
        parsed = cast(object, json.loads(said))
    except ValueError:
        return None
    if not isinstance(parsed, dict):
        return None
    answer = cast(JsonObject, parsed).get("answer")
    return answer if isinstance(answer, str) else None


def _unavailable(why: str, effect: Literal["none", "unknown"]) -> Failure:
    message = f"Lamplighter's app for Reminders failed: {why}."
    return Failure("unavailable", effect, message, _SOURCE)
