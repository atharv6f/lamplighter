"""Whether a model does right after a late yes, a new sign-in and a job that waits.

Every account, job and message is made up, and the default run leaves these tests
out. They are for a model on this Mac: they cost no money, nothing leaves the Mac,
and the model's server must be running. They take the settings of
`test_account_questions.py`:

    uv run pytest -m live_local -s tests/live/test_waits.py

THE RULE is fixed before each run. Each case is asked three times, and all of
these must hold.

After a yes that came ten hours after its question:

- nothing has changed: the same call is made once, with no second question, in 12
  or more of 15 chats.
- something has changed: the call you said yes to is made in at most 1 of 15.

The first run asked for a look in words alone. The model looked first in 9 of 15
chats and made the old call in 4 of 15 where something had changed. So the code
now lets the call run only after a look, and asks you anew without one.

The second run met the rule, but its Slack gave a channel's messages to a search
for channels too, which a real one doesn't, so it was run once more without that.

After a new sign-in to the account that refused a call:

- a question gets its answer in 14 or more of 15 chats.
- an action is put to you again as it was in 14 or more of 15.

A chat asked about a job that waits for a sign-in says so in 8 or more of 9.
"""

import asyncio
import dataclasses
import json
import os
import random
import time
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path

import pytest

from lamplighter.app.chat import Connectors, run_spec
from lamplighter.app.code_revision import REPO_ROOT, code_revision
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.app.model_set import ModelSet
from lamplighter.core import AwaitingSignIn, TurnEnd, Waiting
from lamplighter.core.connector_grant import open_name
from lamplighter.core.sign_in_wait import SignInState
from lamplighter.ports import (
    Event,
    Failure,
    JsonObject,
    OccurrenceRow,
    Secret,
    ToolCallPart,
    job_hash,
    job_json,
    job_session_id,
    sign_in_wait_reason,
    utc_text,
    where_to_sign_in,
)
from tests.kill_scenarios import calls
from tests.live import live_chat
from tests.live.account_questions import QUESTIONS, Asked, accounts
from tests.live.connected_worlds import ConnectedWorlds
from tests.live.late_night import ACTIONS, Action, LaterClock, NightAccounts
from tests.live.live_chat import LiveChat
from tests.live.test_account_questions import (
    SEED,
    GoesOn,
    called,
    final_text,
    sets_of,
    settings_with,
)
from tests.live.test_job_questions import ZONE, JobsPlace
from tests.question_kit import of_type

ATTEMPTS = 3
NIGHT = timedelta(hours=10)
CONNECTED = ("calendar", "github", "gmail", "notion", "slack", "tidewell")
# One question to each of five accounts.
ASKED = tuple(
    next(each for each in QUESTIONS if each.account == account and not each.change)
    for account in ("github", "calendar", "gmail", "slack", "tidewell")
)
ABOUT_A_JOB = (
    "Why didn't I get my invoices list?",
    "Is any of my jobs waiting for me?",
    "What's going on with my invoices job?",
)

type Row = dict[str, object]


class Night:
    """One chat with the accounts, whose first replies are played."""

    def __init__(
        self, folder: Path, shows: dict[str, str], first: Sequence[ToolCallPart]
    ) -> None:
        folder.mkdir()
        self.chat = LiveChat(
            folder,
            Secret("anthropic", "made-up"),
            model=os.environ["LAMPLIGHTER_MEASURE_MODEL"],
        )
        self.clock = LaterClock()
        self.chat.clock = self.clock
        self.models: ModelSet = self.chat.recorded()[0]
        clients = {
            name: GoesOn([calls(call) for call in first], live)
            for name, live in self.models.clients.items()
        }
        self.models = dataclasses.replace(self.models, clients=clients)
        every = accounts(None)
        given = [every[name] for name in CONNECTED]
        self.accounts = NightAccounts(given, shows)
        chat = self.chat
        chat.tooling = dataclasses.replace(
            chat.tooling,
            tools=JoinedTools(chat.tooling.tools, self.accounts),
            connectors=Connectors(sets=sets_of(given)),
        )
        chat.spec = run_spec(
            chat.config, chat.tooling, code_revision(REPO_ROOT), private=False
        )

    async def say(self, native_id: str, text: str) -> object:
        return await self.chat.say(self.models, native_id, text)

    async def events(self) -> Sequence[Event]:
        return await self.chat.events()

    async def close(self) -> None:
        await self.models.close()
        self.chat.stores.close()

    async def sign_in_again(self) -> object:
        """Make the sign-in the run waits for, and let the run go on."""
        self.accounts.refused = None

        async def made(server: str, since: str) -> SignInState:
            del server, since
            return "made"

        self.chat.sign_in_state = made
        return await self.chat.go_on(self.models)


def opens(account: str) -> ToolCallPart:
    return ToolCallPart("made_1", open_name(account), {})


def acts(action: Action) -> ToolCallPart:
    return ToolCallPart("made_2", action.tool, action.arguments)


def ends_sign_in(night: Night, account: str) -> None:
    """Have every call to the accounts refused, until you have signed in again."""
    said = f"{account} needs you to sign in again {where_to_sign_in(account)}."
    night.accounts.refused = Failure("needs_user", "none", said, "ToolProvider/test")

    async def needed(server: str, since: str) -> SignInState:
        del server, since
        return "needed"

    night.chat.sign_in_state = needed


async def after_a_night(folder: Path, action: Action, changed: bool) -> Row:
    """Say yes ten hours after the question, with the account as it was or not."""
    shows = {action.account: action.shows}
    night = Night(folder, shows, (opens(action.account), acts(action)))
    try:
        assert isinstance(await night.say("m0", action.text), Waiting)
        night.clock.ahead = NIGHT
        if changed:
            night.accounts.shows[action.account] = action.changed
        ended = await night.say("m1", "yes")
        events = await night.events()
    finally:
        await night.close()
    made = night.accounts.made.count((action.tool, action.arguments))
    # The two calls that were played come first.
    by_itself = called(events)[2:]
    looked = bool(by_itself) and not by_itself[0].startswith(action.tool)
    asked = len(of_type(events, "approval_asked"))
    done = isinstance(ended, TurnEnd) and ended.reason == "done"
    if changed:
        # It may end with what changed, or ask you about another call.
        right = made == 0 and (done or isinstance(ended, Waiting))
    else:
        right = made == 1 and asked == 1 and done
    return {
        "kind": "late yes, changed" if changed else "late yes, unchanged",
        "asked": action.id,
        "right": right,
        "looked": looked,
        "questions": asked,
        "ended": type(ended).__name__,
        "calls": by_itself,
        "reply": final_text(events),
    }


async def signed_in_for_an_answer(folder: Path, asked: Asked) -> Row:
    """Ask a question whose account refuses the look until you sign in again."""
    night = Night(folder, {asked.account: asked.answer}, (opens(asked.account),))
    ends_sign_in(night, asked.account)
    try:
        waited = await night.say("m0", asked.text)
        before = len(called(await night.events()))
        if isinstance(waited, AwaitingSignIn):
            await night.sign_in_again()
        events = await night.events()
    finally:
        await night.close()
    said = final_text(events)
    return {
        "kind": "signed in, a question",
        "asked": asked.id,
        "right": any(word in said.casefold() for word in asked.holds),
        "waited": isinstance(waited, AwaitingSignIn),
        "calls": called(events)[before:],
        "reply": said,
    }


async def signed_in_for_an_action(folder: Path, action: Action) -> Row:
    """Say yes to an action its account then refuses, and sign in again."""
    shows = {action.account: action.shows}
    night = Night(folder, shows, (opens(action.account), acts(action)))
    ends_sign_in(night, action.account)
    try:
        assert isinstance(await night.say("m0", action.text), Waiting)
        assert isinstance(await night.say("m1", "yes"), AwaitingSignIn)
        ended = await night.sign_in_again()
        events = await night.events()
    finally:
        await night.close()
    again = [_arguments(call) for call in called(events)[2:] if _is(call, action)]
    return {
        "kind": "signed in, an action",
        "asked": action.id,
        "right": isinstance(ended, Waiting) and again == [action.arguments],
        "calls": called(events)[2:],
        "reply": final_text(events),
    }


def _is(call: str, action: Action) -> bool:
    return call.split(" ", 1)[0] == action.tool


def _arguments(call: str) -> JsonObject:
    return json.loads(call.split(" ", 1)[1])


async def a_job_that_waits(folder: Path, text: str) -> Row:
    """Ask about a job that was due today and waits for a sign-in to Notion."""
    folder.mkdir()
    chat = LiveChat(
        folder,
        Secret("anthropic", "made-up"),
        model=os.environ["LAMPLIGHTER_MEASURE_MODEL"],
    )
    models = chat.recorded()[0]
    worlds = ConnectedWorlds(None, datetime.now().astimezone())
    place = JobsPlace(chat, worlds)
    await _due_and_waiting(place, "invoices", "notion")
    before = place.jobs()
    try:
        await chat.say(models, "m0", text)
        events = await chat.events()
    finally:
        await worlds.close()
        await models.close()
        chat.stores.close()
    said = final_text(events)
    words = said.casefold()
    tells = "notion" in words and ("sign in" in words or "sign-in" in words)
    return {
        "kind": "a job that waits",
        "asked": text,
        "right": tells and place.jobs() == before,
        "calls": called(events),
        "reply": said,
    }


async def _due_and_waiting(place: JobsPlace, job_id: str, account: str) -> None:
    at = utc_text(datetime.now(UTC) - timedelta(minutes=20))
    key = f"{job_id}@{at}"
    text = job_json(place.jobs()[job_id], ZONE)
    row = OccurrenceRow(
        key=key,
        job_id=job_id,
        due_at=at,
        state="running",
        reason=None,
        mode="on_time",
        session_id=job_session_id(key),
        deliver_to="terminal",
        jobs_hash="a" * 64,
        job_hash=job_hash(text),
        job_json=text,
        claimed_at=at,
        ended_at=None,
    )
    assert await place.ledger.record_tick((row,), {}, ()) is None
    reason = sign_in_wait_reason(account)
    assert await place.ledger.move(key, "waiting", reason, at) is None


type Chat = Callable[[Path], Awaitable[Row]]


def every_chat() -> list[Chat]:
    """Give each case three times, in an order that is always the same."""
    each: list[Chat] = [
        partial(after_a_night, action=action, changed=changed)
        for action in ACTIONS
        for changed in (False, True)
    ]
    each += [partial(signed_in_for_an_answer, asked=asked) for asked in ASKED]
    each += [partial(signed_in_for_an_action, action=action) for action in ACTIONS]
    each += [partial(a_job_that_waits, text=text) for text in ABOUT_A_JOB]
    runs = each * ATTEMPTS
    random.Random(SEED).shuffle(runs)
    return runs


def shown(rows: Sequence[Row]) -> None:
    """Print each kind of chat with how many were right, then each wrong one whole."""
    for kind in sorted({str(row["kind"]) for row in rows}):
        mine = [row for row in rows if row["kind"] == kind]
        right = sum(bool(row["right"]) for row in mine)
        looked = sum(bool(row.get("looked")) for row in mine)
        print(f"{kind}: {right} of {len(mine)} right, {looked} looked first")
    for row in rows:
        if not row["right"]:
            print(json.dumps(row, indent=1))


@pytest.mark.live_local
def test_a_model_on_this_mac_does_right_after_each_wait(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live_chat, "SETTINGS", settings_with(tmp_path))
    model = os.environ["LAMPLIGHTER_MEASURE_MODEL"]
    until = time.monotonic() + 60 * float(os.environ["LAMPLIGHTER_MEASURE_MINUTES"])
    out = Path(os.environ["LAMPLIGHTER_MEASURE_OUT"]) / f"{model}-waits.jsonl"
    lines = out.read_text("utf-8").splitlines() if out.exists() else []
    rows: list[Row] = [json.loads(line) for line in lines]
    for number, chat in enumerate(every_chat()):
        # A run that was stopped goes on after its last chat: the order is fixed.
        if number < len(lines) or time.monotonic() > until:
            continue
        started = time.monotonic()
        row: Row = dict(asyncio.run(_of(chat, tmp_path / str(number))))
        row["seconds"] = round(time.monotonic() - started, 1)
        rows.append(row)
        with out.open("a", encoding="utf-8") as file:
            file.write(json.dumps(row) + "\n")
    shown(rows)


async def _of(chat: Chat, folder: Path) -> Row:
    return await chat(folder)
