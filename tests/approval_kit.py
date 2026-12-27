"""A chat whose launch asks for your yes, with an answer typed once the question shows.

The kill kit's world, with a channel that types the answer into the inbox
when it shows a question, as you would at a terminal. The input has ended
in every process, so a process leaves the question open, and the next one
finds the answer. With no answer, time moves past the question's end
before each later process. The checks are the rules every chat with a
question keeps, whatever was killed.
"""

import dataclasses
from collections import Counter as Tally
from collections.abc import Sequence

from lamplighter.adapters import ScriptedChannel
from lamplighter.core.policy import Rule
from lamplighter.core.question import closed_text, set_aside_text
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import (
    DeliveryReceipt,
    Event,
    Failure,
    Outbound,
    closed_out_id,
    out_id_for,
    utc_text,
)
from tests.chat_kit import Outcome
from tests.kill_kit import (
    INTERRUPTED_ANSWERS,
    Point,
    Scenario,
    World,
    broken_rules,
    call,
    changes_wrong,
    ended,
    new_world,
    run_process,
)
from tests.kill_scenarios import calls, text
from tests.projection_checks import quick_wrong
from tests.question_kit import with_rules
from tests.run_history import SESSION, SPEC, inbound
from tests.span_checks import spans_wrong

ASKS = "asks for your yes"
ASKED = with_rules(Rule("ask_launch", "ask", tool="launch"))
# Past the time a question stays open.
LATER_S = SPEC.approval_ms // 1000 + 1
# Enough processes to finish after a kill in any of them.
PROCESSES = 4
# What the call is answered when its question closes without a yes.
ANSWERED = {"no": "declined", None: "expired", "hello": "superseded"}
# The event that closes a question with nothing run and a notice, by answer.
ENDING = {None: "approval_expired", "hello": "approval_superseded"}

type Answer = str | None
type Kill = tuple[int, Point]


class AnsweringChannel(ScriptedChannel):
    """Types the answer into the inbox each time it shows a question.

    The answer's id comes from the question's, so a question shown again
    after a kill types nothing new.
    """

    def __init__(self, world: World, answer: Answer) -> None:
        super().__init__([], world.clock)
        self._world = world
        self._answer = answer

    async def send(self, out: Outbound) -> DeliveryReceipt | Failure:
        receipt = await super().send(out)
        if self._answer is not None and ASKS in out.text:
            now = utc_text(self._world.clock.now())
            typed = dataclasses.replace(
                inbound(f"answer-{out.out_id[:12]}", self._answer),
                sent_at=now,
                received_at=now,
            )
            accepted = await self._world.stores.inbox.accept(typed)
            assert not isinstance(accepted, Failure), accepted
        return receipt


def launch(spec: RunSpec = ASKED) -> Scenario:
    """A chat that asks to launch the rocket, then says it is done."""
    return Scenario(
        "a launch that asks for your yes",
        waiting=(inbound("m1", "Launch the rocket."),),
        script={
            "Launch the rocket.": (
                calls(call("c1", "launch", what="rocket")),
                text("Launched, or not."),
            ),
            "hello": (text("Hello to you."),),
        },
        spec=spec,
        tools="world",
    )


def world_for(scenario: Scenario, answer: Answer) -> World:
    world = new_world(scenario)
    world.channel = AnsweringChannel(world, answer)
    return world


def later(world: World) -> None:
    """Move time past the end of any question asked so far."""
    # No process runs between two, so nothing sleeps on the clock.
    assert world.clock.sleepers == 0
    world.clock.seconds += LATER_S


def played(
    answer: Answer, kill: Kill | None = None, late_from: int | None = None
) -> World:
    """Run the chat over its processes, killing process `kill[0]` at `kill[1]`.

    With no answer, time moves past the question's end before each process
    after the first. With `late_from`, it moves so before that process too.
    """
    scenario = launch()
    world = world_for(scenario, answer)
    for number in range(1, PROCESSES + 1):
        if (answer is None and number > 1) or number == late_from:
            later(world)
        at = kill[1] if kill is not None and kill[0] == number else None
        run_process(world, scenario, at)
    return world


def calls_per_process(answer: Answer) -> list[int]:
    """Give the port calls each process of the chat with no kill makes."""
    scenario = launch()
    world = world_for(scenario, answer)
    counts: list[int] = []
    for number in range(1, PROCESSES + 1):
        if answer is None and number > 1:
            later(world)
        counts.append(run_process(world, scenario).calls)
    return counts


def chat_wrong(world: World, messages: int) -> list[str]:
    """Give each rule of the kill kit, and of questions, that the world breaks."""
    stores = ended(world)
    events = stores.events
    replies = {out_id_for(SESSION, e.seq) for e in of(events, "reply_ready")}
    shown = [out for out in stores.sent if out.out_id in replies]
    wrong = broken_rules(
        dataclasses.replace(stores, sent=shown), world.starts, messages
    )
    wrong += changes_wrong(events, world.rows, world.changes)
    wrong += spans_wrong(events) + quick_wrong(events)
    return wrong + requests_wrong(events) + notices_wrong(stores, replies)


def requests_wrong(events: Sequence[Event]) -> list[str]:
    """Each question closes once, and its yes is used at most once and only after it.

    A yes to several calls is used at most once by each.
    """
    wrong: list[str] = []
    closed = Tally(
        str(e.payload["approval_id"])
        for e in of(
            events, "approval_answered", "approval_expired", "approval_superseded"
        )
    )
    used = Tally(
        (str(e.payload["approval_id"]), e.payload.get("approval_place"))
        for e in of(events, "tool_intent")
        if "approval_id" in e.payload
    )
    for asked in of(events, "approval_asked"):
        approval_id = str(asked.payload["approval_id"])
        if closed[approval_id] != 1:
            wrong.append(f"question {approval_id} closed {closed[approval_id]} times")
    wrong += [
        f"the yes to {name} was used {n} times" for name, n in used.items() if n > 1
    ]
    yes = {
        str(e.payload["approval_id"]): e.seq
        for e in of(events, "approval_answered")
        if e.payload["answer"] == "yes"
    }
    for intent in of(events, "tool_intent"):
        approval_id = intent.payload.get("approval_id")
        if (
            approval_id is not None
            and yes.get(str(approval_id), intent.seq) >= intent.seq
        ):
            wrong.append(f"the intent at {intent.seq} came before its yes")
    return wrong


def notices_wrong(stores: Outcome, replies: set[str]) -> list[str]:
    """Each question and closing notice is shown once unlabelled, and is one we know.

    A question has at most one closing notice, and it tells of the ending
    the log saved.
    """
    events = stores.events
    known = set[str]()
    wrong: list[str] = []
    for asked in of(events, "approval_asked"):
        closing = closed_out_id(SESSION, asked.seq)
        known.update((out_id_for(SESSION, asked.seq), closing))
        told = {out.text for out in stores.sent if out.out_id == closing}
        expected = _closing_texts(events, asked)
        if told - expected:
            wrong.append(f"question {asked.seq} was told {told}, not {expected}")
    firsts = Tally(
        out.out_id
        for out in stores.sent
        if out.out_id not in replies and not out.maybe_duplicate
    )
    wrong += [f"{out_id} shown {n} times" for out_id, n in firsts.items() if n != 1]
    wrong += [f"{out_id} is no notice we know" for out_id in set(firsts) - known]
    return wrong


def _closing_texts(events: Sequence[Event], asked: Event) -> set[str]:
    # The notice the saved closing of a question of the launch leaves, if any.
    approval_id = asked.payload["approval_id"]
    for event in of(events, "approval_expired", "approval_superseded"):
        if event.payload["approval_id"] != approval_id:
            continue
        if event.type == "approval_expired":
            return {closed_text("launch", str(asked.payload["expires_at"]))}
        if event.payload["by"] == "message":
            return {set_aside_text("launch")}
    return set()


def outcome_wrong(world: World, answer: Answer) -> list[str]:
    """The launch ran once on a yes, or never, and the call has the answer it should."""
    events = ended(world).events
    launched = len(world.made.launched)
    answers = [e.payload.get("harness") for e in of(events, "tool_result")]
    asked = of(events, "approval_asked")
    wrong = [] if len(asked) == 1 else [f"{len(asked)} questions"]
    if answer == "yes":
        # A kill after the intent settles the launch, which has no check:
        # it is answered as cut off, and never run again.
        cut_off = any(harness in INTERRUPTED_ANSWERS for harness in answers)
        if launched > 1 or (launched == 0 and not cut_off):
            wrong.append(f"launched {launched} times after a yes, answers {answers}")
        return wrong
    if launched:
        wrong.append(f"launched {launched} times with no yes")
    if answers != [ANSWERED[answer]]:
        wrong.append(f"the call was answered {answers}")
    ending = ENDING.get(answer)
    if ending is not None:
        closings = [e.type for e in of(events, ending)]
        notice = closed_out_id(SESSION, asked[0].seq) if asked else ""
        if not closings or notice not in {out.out_id for out in ended(world).sent}:
            wrong.append(f"no {ending} and its notice")
    return wrong


def of(events: Sequence[Event], *kinds: str) -> list[Event]:
    return [event for event in events if event.type in kinds]
