"""A call the app hands over is asked about, made as you left it, and asks no model."""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Literal

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.core import run_turn
from lamplighter.core.account_picks import SavedPick, pick_of
from lamplighter.core.counted_runs import counts_as_a_run
from lamplighter.core.event_types import (
    ACCOUNT_PICKED,
    APPROVAL_ASKED,
    TOOL_RESULT,
)
from lamplighter.core.handed_call import handed_spec
from lamplighter.core.policy import Rule
from lamplighter.core.reply_places import MAC_CHANNEL
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import (
    HANDED_CHANNEL,
    RUN_END,
    RUN_STARTED,
    USER_MESSAGE,
    ChangedCall,
    Event,
    Failure,
    HandedCall,
    Inbound,
    JsonObject,
    SavedProof,
    ToolEntry,
    utc_text,
)
from tests.loop_kit import Loop, in_memory
from tests.model_by_request import ModelByRequest
from tests.run_history import SESSION, inbound
from tests.test_account_step import BOTH, HOME, LEE, WORK, TwoMailboxes, spec_of

DRAFT: JsonObject = {"to": LEE, "text": "The plan is attached."}
FREE = Rule("drafts-are-free", "allow", tool="gmail__draft")


def no_model(_request: object) -> ScriptedReply:
    """Play a model that no handed call may ask."""
    raise AssertionError("a handed call asks no model")


@dataclass
class Press:
    """One press in the app, whose session makes the call it hands over."""

    spec: RunSpec = BOTH
    tools: TwoMailboxes = field(default_factory=TwoMailboxes)
    account: str | None = None
    loop: Loop = field(init=False)

    def __post_init__(self) -> None:
        """Hand the call over, and carry its session on."""
        self.loop = in_memory(ModelByRequest(no_model), tools=self.tools)
        self.sends(handed(HandedCall("gmail", "draft", DRAFT, self.account)))

    def sends(self, row: Inbound) -> None:
        asyncio.run(self._sends(row))

    async def _sends(self, row: Inbound) -> None:
        accepted = await self.loop.inbox.accept(row)
        assert not isinstance(accepted, Failure), accepted
        await self.carry_on()

    async def carry_on(self) -> None:
        turned = await run_turn(SESSION, handed_spec(self.spec, ()), self.loop.deps)
        assert not isinstance(turned, Failure), turned

    def answers(
        self,
        text: Literal["yes", "no"],
        *changes: ChangedCall,
        proof: SavedProof | None = None,
    ) -> None:
        """Press a button on the card, with what you changed in it."""
        (asked,) = self.of(APPROVAL_ASKED)
        press = replace(
            inbound("press", ""),
            channel=MAC_CHANNEL,
            kind="approval_answer",
            approval_id=str(asked.payload["approval_id"]),
            answer=text,
            changes=changes,
            proof=proof,
            sent_at=self.now(),
            received_at=self.now(),
        )
        self.sends(press)

    def now(self) -> str:
        return utc_text(self.loop.clock.now())

    def events(self) -> tuple[Event, ...]:
        return asyncio.run(self.loop.events(SESSION))

    def of(self, kind: str) -> Sequence[Event]:
        return [each for each in self.events() if each.type == kind]

    def picks(self) -> list[SavedPick]:
        return [pick_of(each) for each in self.of(ACCOUNT_PICKED)]


class _SeenByOthers(TwoMailboxes):
    """The same tools, each of which others see the change of."""

    def list_tools(self) -> tuple[ToolEntry, ...]:
        return tuple(
            replace(each, seen_by_others=True) for each in super().list_tools()
        )


def handed(call: HandedCall) -> Inbound:
    """Give the row that hands a call over."""
    return replace(
        inbound("h1", "Draft an email in Gmail"), channel=HANDED_CHANNEL, handed=call
    )


def test_it_is_asked_about_and_nothing_is_done_before_the_yes() -> None:
    press = Press()
    (asked,) = press.of(APPROVAL_ASKED)
    assert press.tools.done == []
    assert "In Gmail: Personal (jo@larkspur.example)" in str(asked.payload["summary"])
    assert press.of(RUN_END) == []


def test_your_yes_makes_the_call_and_the_run_ends_with_no_word_to_anyone() -> None:
    press = Press()
    press.answers("yes")
    assert press.tools.done == [("gmail__draft", DRAFT)]
    (ended,) = press.of(RUN_END)
    assert (ended.payload["reason"], ended.payload["detail"]) == ("done", "")
    # Only the card went out. The end has no message of its own.
    assert [row.kind for row in asyncio.run(press.loop.due())] == ["approval_request"]


def test_your_no_does_nothing_and_ends_the_run() -> None:
    press = Press()
    press.answers("no")
    assert press.tools.done == []
    (result,) = press.of(TOOL_RESULT)
    assert result.payload["harness"] == "declined"
    assert len(press.of(RUN_END)) == 1


def test_it_is_made_as_you_changed_it_on_the_card() -> None:
    press = Press()
    press.answers("yes", ChangedCall(0, {"text": "The plan."}, account="gmail2"))
    assert press.tools.done == [("gmail2__draft", {"to": LEE, "text": "The plan."})]


def test_it_asks_also_where_a_rule_lets_the_same_call_run() -> None:
    press = Press(replace(BOTH, rules=(FREE,)))
    (asked,) = press.of(APPROVAL_ASKED)
    assert press.tools.done == []
    assert asked.payload["rule_id"] == "handed_call"


@pytest.mark.parametrize(
    ("spec", "account", "goes_to", "rule"),
    [
        (spec_of(HOME), None, "gmail", "only"),
        (BOTH, None, "gmail", "main"),
        (
            spec_of(replace(HOME, main=False), replace(WORK, main=True)),
            None,
            "gmail2",
            "main",
        ),
        (BOTH, "gmail2", "gmail2", "there"),
        (spec_of(replace(HOME, main=False), WORK), None, "gmail", "main"),
    ],
    ids=[
        "the only one",
        "the main one",
        "the main one, not the first",
        "the one named",
        "no main one",
    ],
)
def test_the_account_it_goes_to(
    spec: RunSpec, account: str | None, goes_to: str, rule: str
) -> None:
    (pick,) = Press(spec, account=account).picks()
    assert (pick.account, pick.rule) == (goes_to, rule)


@pytest.mark.parametrize("account", [None, "gmail3"])
def test_with_no_such_account_nothing_is_asked_and_the_run_ends(
    account: str | None,
) -> None:
    spec = replace(BOTH, connector_sets=()) if account is None else BOTH
    press = Press(spec, account=account)
    (result,) = press.of(TOOL_RESULT)
    assert result.payload["harness"] == "unknown_tool"
    assert press.of(APPROVAL_ASKED) == [] and len(press.of(RUN_END)) == 1


def test_it_is_no_run_of_the_day_and_no_outside_text_is_read_by_its_start() -> None:
    press = Press()
    (started,) = press.of(RUN_STARTED)
    assert started.payload["trigger"] == "handed"
    assert not counts_as_a_run(started.payload)
    assert "preloaded_sets" not in started.payload
    assert len(press.of(USER_MESSAGE)) == 1


def test_a_yes_from_yesterday_is_carried_out_and_no_model_is_told_to_look() -> None:
    # Others see it, so a model would be told to look again before it is done.
    press = Press(replace(BOTH, approval_ms=3 * 86_400_000), tools=_SeenByOthers())
    asyncio.run(press.loop.clock.sleep(30 * 3_600))
    press.answers("yes", proof=SavedProof(kind="presence", by="touch_id"))
    assert press.tools.done == [("gmail__draft", DRAFT)]
