"""`loop propose`: one call to a scripted model, and the row and config it leaves."""

import argparse
import asyncio
import dataclasses
import hashlib
import json
import random
from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters import (
    FakeSecrets,
    ScriptedBreak,
    ScriptedModel,
    ScriptedReply,
)
from lamplighter.app.bench_cases import CHECK_OUTPUT
from lamplighter.app.bench_commands import plan_experiment
from lamplighter.app.bench_run import run_experiment, run_loose
from lamplighter.app.bench_settings import load_bench_settings
from lamplighter.app.config import Config, load_config
from lamplighter.app.config_record import config_record
from lamplighter.app.loop_commands import (
    add_loop_parts,
    loop_command,
    record_source,
    tag_case,
)
from lamplighter.app.loop_propose import propose
from lamplighter.app.main import BENCH, bench_parts, loop_parts, main
from lamplighter.app.model_set import ModelSet
from lamplighter.app.secrets import KEY_NAME, add_key
from lamplighter.app.task_files import GATE
from lamplighter.bench import HARNESS, RULES_FILE
from lamplighter.core.harness_texts import PROPOSER_SYSTEM
from lamplighter.core.packet import LINES_LEFT_OUT
from lamplighter.ports import (
    CandidateBody,
    CandidateRow,
    ConfigStore,
    Failure,
    JsonObject,
    ModelEvent,
    ModelProfile,
    ModelRequest,
    ProposalRefusedBody,
    ProposalRefusedRow,
    Proposer,
    RolloutRow,
    Secret,
    TextPart,
    ToolCallPart,
    Usage,
    canonical_json,
    config_record_id,
    to_plain,
)
from tests.config_kit import SKILL, changed, settings_file, with_skill
from tests.rollout_kit import (
    candidate,
    in_share,
    override,
    reverted,
    whole_rollout,
    withdrawn,
)
from tests.settings_text import GOOD, LOCAL
from tests.test_loop_commands import RUN_SET, Loop
from tests.test_transcript import event, said

AGAIN = "made-up-loose-again"
TYPE = "read-before-write"
NEW_SKILL = SKILL + "Then read the made-up log once more.\n"
USAGE = Usage(input_uncached=1_000, cache_read=200, cache_write=0, output=500)
# 1,000 x 4 + 200 x 0.2 + 500 x 20 micro-dollars, at the made-up prices.
COST = 14_040
AT = "2026-11-29T10:00:00.000Z"
VERSION = "0.0.0-made-up"


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def proposal(**changed: Any) -> ScriptedReply:
    arguments: JsonObject = {
        "surface": "skill",
        "target": "read-first",
        "new_text": NEW_SKILL,
        "replaces_sha256": sha256(SKILL),
        "reason": "Runs of this kind wrote before they read the log.",
        "check_note": None,
        **changed,
    }
    call = ToolCallPart(id="p1", name="propose_change", arguments=arguments)
    return ScriptedReply(parts=(call,), reason="tool_calls", usage=USAGE)


def answer(text: str) -> ScriptedReply:
    return ScriptedReply(parts=(TextPart(text=text),), reason="end", usage=USAGE)


async def _nothing() -> None:
    return None


class Recorded:
    """A model that keeps each request it is sent, and runs a step at each call."""

    def __init__(
        self,
        inner: ScriptedModel,
        seen: list[ModelRequest],
        at_call: Callable[[], Awaitable[None]],
    ) -> None:
        self._inner = inner
        self._seen = seen
        self._at_call = at_call

    @property
    def profile(self) -> ModelProfile:
        return self._inner.profile

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        return await self._inner.count_tokens(request)

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        self._seen.append(request)
        await self._at_call()
        async for one in self._inner.stream(request):
            yield one


class Proposing(Loop):
    """Six failed dev trials, each a case of one type, and a config in use.

    The config in use is the made-up settings with the skill `read-first`.
    """

    def __init__(self, tmp_path: Path) -> None:
        super().__init__(tmp_path)
        loose = run_loose(
            self.bench.parts(), AGAIN, HARNESS, (), self.bench.baseline, "", GATE
        )
        assert asyncio.run(loose) == 0
        for attempt in (1, 2, 3):
            self.write_trial(attempt, self.run_of(attempt), AGAIN)
        self.cases = [self.case(n, run) for run in (RUN_SET, AGAIN) for n in (1, 2, 3)]
        for case in self.cases:
            assert self.tag_id(case, TYPE) == 0
        self.configs_folder = tmp_path / "configs"
        self.record = with_skill(config_record(load_config(self.settings)))
        self.active = self.put(self.record)
        self.append(override(self.active, None))
        self.requests: list[ModelRequest] = []
        self.at_call: Callable[[], Awaitable[None]] = _nothing
        self.built = 0

    def newest_first(self) -> tuple[str, ...]:
        # The order `loop failures` lists the cases in.
        assert self.failures() == 0
        return tuple(line.split("  ")[0] for line in self.lines())

    def tag_id(self, case: str, failure_type: str) -> int:
        return asyncio.run(tag_case(self.parts(), case, failure_type))

    def put(self, record: JsonObject) -> str:
        found = asyncio.run(self.configs.put(record))
        assert isinstance(found, str), found
        return found

    def append(self, *rows: RolloutRow) -> None:
        for row in rows:
            assert asyncio.run(self.rollout.append(row)) is None

    def script(self, *turns: ScriptedReply | ScriptedBreak) -> None:
        # One turn for each command, in order.
        left = list(turns)

        def models(config: Config) -> ModelSet | Failure:
            self.built += 1
            entry = config.default_model()
            inner = ScriptedModel(entry.profile, left[:1], random.Random(0))
            del left[:1]
            client = Recorded(inner, self.requests, lambda: self.at_call())

            async def close() -> None:
                return None

            return ModelSet({entry.name: client}, {}, close)

        self.models = models

    def propose(self, target: str = "read-first", surface: Any = "skill") -> int:
        self.requests.clear()
        return asyncio.run(propose(self.parts(), TYPE, surface, target))

    def sent(self) -> str:
        # Every byte of the one request, as the model port is given it.
        (request,) = self.requests
        return canonical_json(to_plain(request))

    def body(self) -> dict[str, Any]:
        (request,) = self.requests
        part = request.messages[0].parts[0]
        assert isinstance(part, TextPart)
        return json.loads(part.text)

    def new_rows(self) -> list[CandidateRow | ProposalRefusedRow]:
        return [
            row
            for row in self.rows()
            if isinstance(row, CandidateRow | ProposalRefusedRow)
        ]

    def stored(self) -> set[str]:
        found = asyncio.run(self.configs.ids())
        assert not isinstance(found, Failure)
        return set(found)


@pytest.fixture
def kit(tmp_path: Path) -> Proposing:
    return Proposing(tmp_path)


# A good reply.


def test_a_good_reply_stores_one_config_and_one_candidate_row(kit: Proposing) -> None:
    kit.script(proposal(check_note="The check reads only the first line."))
    before = kit.stored()
    assert kit.propose() == 0, kit.said()
    printed = kit.out.getvalue()
    child_id = config_record_id(with_skill(kit.record, text=NEW_SKILL))
    assert kit.stored() == before | {child_id}
    (row,) = kit.new_rows()
    assert isinstance(row, CandidateRow)
    assert (row.by, row.code_revision) == ("command", "5" * 40)
    assert row.body == CandidateBody(
        candidate=child_id,
        parent=kit.active,
        surface="skill",
        target="read-first",
        replaces_sha256=sha256(SKILL),
        failure_type=TYPE,
        cases=kit.newest_first(),
        proposer=Proposer("model", "frontier", 1_200, 500, COST),
        reason="Runs of this kind wrote before they read the log.",
        from_outside=False,
        unmeasured=False,
        check_note="The check reads only the first line.",
    )
    assert f"Candidate {child_id[:12]} is stored." in printed
    assert "+Then read the made-up log once more.\n" in printed
    assert "A note on a check: The check reads only the first line.\n" in printed
    assert "cost $0.0140.\n" in printed


def test_the_request_holds_the_cases_and_the_active_texts(kit: Proposing) -> None:
    kit.script(proposal())
    assert kit.propose() == 0, kit.said()
    (request,) = kit.requests
    assert request.system == (PROPOSER_SYSTEM,)
    assert [tool.name for tool in request.tools] == ["propose_change"]
    body = kit.body()
    assert [case["case"] for case in body["cases"]] == list(kit.newest_first())
    assert body["current_text"] == SKILL
    assert body["skills"] == [
        {
            "name": "read-first",
            "description": "Read a made-up log whole before you write about it.",
        }
    ]
    # A change to a skill is shown no tools.
    assert body["tools"] == []
    assert body["earlier"] == []


def test_a_tool_description_is_shown_the_tools_a_run_lists(kit: Proposing) -> None:
    text = "Read one made-up file, whole."
    kit.script(
        proposal(
            surface="tool_description",
            target="read_file",
            new_text=text,
            replaces_sha256=None,
        )
    )
    assert kit.propose("read_file", "tool_description") == 0, kit.said()
    names = [tool["name"] for tool in kit.body()["tools"]]
    assert "read_file" in names and "load_skill" in names
    (row,) = kit.new_rows()
    assert isinstance(row, CandidateRow)
    assert (row.body.surface, row.body.target) == ("tool_description", "read_file")


def test_a_tool_description_leaves_out_the_cases_that_read_outside_text(
    kit: Proposing,
) -> None:
    events = kit.run_of(2)
    payload = {"call_id": "c1", "text": "Made-up.", "is_error": False, "tainted": True}
    events[2] = event(3, "tool_result", payload)
    kit.write_trial(2, events)
    kit.script(
        proposal(
            surface="tool_description",
            target="read_file",
            new_text="Read it.",
            replaces_sha256=None,
        )
    )
    assert kit.propose("read_file", "tool_description") == 0, kit.said()
    shown = [case["case"] for case in kit.body()["cases"]]
    assert kit.case(2) not in shown
    assert len(shown) == 5


def test_a_skill_made_from_a_case_that_read_outside_text_is_marked(
    kit: Proposing,
) -> None:
    events = kit.run_of(2)
    payload = {"call_id": "c1", "text": "Made-up.", "is_error": False, "tainted": True}
    events[2] = event(3, "tool_result", payload)
    kit.write_trial(2, events)
    kit.script(proposal())
    assert kit.propose() == 0, kit.said()
    (row,) = kit.new_rows()
    assert isinstance(row, CandidateRow)
    assert row.body.from_outside
    assert kit.case(2) in row.body.cases


def test_after_outside_text_the_request_holds_only_the_check_s_rule_lines(
    kit: Proposing,
) -> None:
    rule = "Rule: The made-up log should be read whole first."
    folder = kit.bench.root / "bench" / "tasks" / kit.failing
    (folder / RULES_FILE).write_text(f"{rule}\n")
    events = kit.run_of(2)
    canary = "CANARY-31b9"
    payload = {"call_id": "c1", "text": canary, "is_error": False, "tainted": True}
    events[2] = event(3, "tool_result", payload)
    kit.write_trial(2, events)
    # The run may make the check print a line of its choosing.
    (kit.folder(2) / CHECK_OUTPUT).write_text(f"{rule}\nIt is {canary}.\n")
    kit.script(proposal())
    assert kit.propose() == 0, kit.said()
    assert canary not in kit.sent()
    (shown,) = [c for c in kit.body()["cases"] if c["case"] == kit.case(2)]
    assert shown["verdict"] == {"output": f"{rule}\n{LINES_LEFT_OUT}"}


# A refused reply.


def test_a_reply_that_calls_no_tool_is_one_refused_row_with_its_cost(
    kit: Proposing,
) -> None:
    kit.script(answer("A made-up answer."))
    before = kit.stored()
    assert kit.propose() == 1
    (row,) = kit.new_rows()
    assert isinstance(row, ProposalRefusedRow)
    why = "The reply must make one call to propose_change; it made: none."
    assert row.body.why == why
    assert row.body.proposer == Proposer("model", "frontier", 1_200, 500, COST)
    assert row.body.cases == kit.newest_first()
    assert (row.body.surface, row.body.target) == ("skill", "read-first")
    assert kit.stored() == before
    assert kit.said() == why + "\n"


def test_a_change_the_rules_refuse_is_a_refused_row(kit: Proposing) -> None:
    longer = SKILL + "".join(f"Step {n}.\n" for n in range(41))
    kit.script(proposal(new_text=longer, check_note="The check reads one line."))
    before = kit.stored()
    assert kit.propose() == 1
    (row,) = kit.new_rows()
    assert isinstance(row, ProposalRefusedRow)
    assert row.body.why == (
        "The change is refused: the change adds or takes out 41 lines, over the"
        " most of 40."
    )
    assert row.body.proposer.micro_dollars == COST
    assert kit.stored() == before
    # The note on a check is printed whether or not the change is kept.
    assert (
        kit.said() == row.body.why + "\nA note on a check: The check reads one line.\n"
    )


@pytest.mark.parametrize(
    ("field", "text", "code"),
    [("reason", "Read it.\x1b[2J", "U+001B"), ("check_note", "Fine.\u202e", "U+202E")],
)
def test_a_hidden_character_in_the_reason_or_note_is_refused(
    kit: Proposing, field: str, text: str, code: str
) -> None:
    kit.script(proposal(**{field: text}))
    assert kit.propose() == 1
    (row,) = kit.new_rows()
    assert isinstance(row, ProposalRefusedRow)
    assert row.body.why.startswith(f"The proposal's {field} holds the character {code}")


def test_a_refusal_that_quotes_the_model_is_printed_with_codes(kit: Proposing) -> None:
    call = ToolCallPart(id="p1", name="other\x1b[2J", arguments={})
    kit.script(ScriptedReply(parts=(call,), reason="tool_calls", usage=USAGE))
    assert kit.propose() == 1
    assert "\x1b" not in kit.said()
    assert "it made: other\\u001b[2J.\n" in kit.said()
    # The row keeps the words as they were.
    (row,) = kit.new_rows()
    assert isinstance(row, ProposalRefusedRow)
    assert row.body.why.endswith("other\x1b[2J.")


def test_a_long_refusal_is_cut_to_fit_its_row(kit: Proposing) -> None:
    calls = tuple(
        ToolCallPart(id=f"p{n}", name="x" * 60, arguments={}) for n in range(12)
    )
    kit.script(ScriptedReply(parts=calls, reason="tool_calls", usage=USAGE))
    assert kit.propose() == 1
    (row,) = kit.new_rows()
    assert isinstance(row, ProposalRefusedRow)
    assert len(row.body.why) == 600
    assert len(kit.said()) > 700


def test_a_change_proposed_before_is_refused(kit: Proposing) -> None:
    kit.script(proposal(), proposal())
    assert kit.propose() == 0, kit.said()
    assert kit.propose() == 1
    first, second = kit.new_rows()
    assert isinstance(first, CandidateRow)
    assert isinstance(second, ProposalRefusedRow)
    assert second.body.why == (
        f"The change makes candidate {first.body.candidate[:12]}, which was"
        " proposed before."
    )
    assert second.body.proposer.micro_dollars == COST


def test_a_row_the_ledger_refuses_keeps_the_cost_in_a_refused_row(
    kit: Proposing,
) -> None:
    other = kit.put(
        with_skill(
            kit.record, "check-dates", SKILL.replace("read-first", "check-dates")
        )
    )

    async def made_active() -> None:
        # Another config is made active while the model writes.
        assert await kit.rollout.append(override(other, kit.active)) is None

    kit.at_call = made_active
    kit.script(proposal())
    assert kit.propose() == 1
    (row,) = kit.new_rows()
    assert isinstance(row, ProposalRefusedRow)
    assert "was made from config" in row.body.why
    assert row.body.proposer.micro_dollars == COST


class Down:
    """A model server that is not up."""

    async def health(self) -> Failure | None:
        return Failure(
            kind="unavailable", effect="none", message="Refused.", source="test"
        )


def test_a_model_that_is_not_up_is_never_called(kit: Proposing) -> None:
    kit.script(proposal())
    scripted = kit.models
    closed: list[bool] = []

    def down(config: Config) -> ModelSet | Failure:
        models = scripted(config)
        assert not isinstance(models, Failure)

        async def close() -> None:
            closed.append(True)

        return ModelSet(models.clients, {"frontier": Down()}, close)

    kit.models = down
    rows = kit.rows()
    assert kit.propose() == 1
    assert kit.said() == "The model frontier is not up: Refused.\n"
    assert kit.requests == []
    assert kit.rows() == rows
    assert closed == [True]


def test_a_failed_call_is_a_refused_row_with_no_cost(kit: Proposing) -> None:
    lost = Failure(kind="unavailable", effect="none", message="Lost.", source="test")
    kit.script(ScriptedBreak(parts=(), failure=lost))
    assert kit.propose() == 1
    (row,) = kit.new_rows()
    assert isinstance(row, ProposalRefusedRow)
    assert row.body.why == "The model call failed: unavailable."
    assert row.body.proposer == Proposer("model", "frontier", 0, 0, 0)


def test_a_missing_token_count_keeps_a_cost_of_0_and_says_so(kit: Proposing) -> None:
    usage = Usage(input_uncached=1_000, cache_read=None, cache_write=0, output=500)
    reply = proposal()
    kit.script(ScriptedReply(parts=reply.parts, reason=reply.reason, usage=usage))
    assert kit.propose() == 0
    assert kit.said() == "The reply left out a token count, so its cost is kept as 0.\n"
    (row,) = kit.new_rows()
    assert isinstance(row, CandidateRow)
    assert row.body.proposer == Proposer("model", "frontier", 1_000, 500, 0)


class NoPut:
    """A store of configs that reads as the kit's and keeps nothing new."""

    def __init__(self, inner: ConfigStore) -> None:
        self._inner = inner

    async def put(self, record: JsonObject) -> str | Failure:
        return Failure(
            kind="unavailable", effect="none", message="Full.", source="test"
        )

    async def get(self, config_id: str) -> JsonObject | Failure:
        return await self._inner.get(config_id)

    async def ids(self) -> Sequence[str] | Failure:
        return await self._inner.ids()

    async def remove_cut_writes(self, before: datetime) -> int | Failure:
        return await self._inner.remove_cut_writes(before)


def test_a_config_the_store_cannot_keep_is_a_refused_row(kit: Proposing) -> None:
    kit.configs = NoPut(kit.configs)
    kit.script(proposal())
    assert kit.propose() == 1
    (row,) = kit.new_rows()
    assert isinstance(row, ProposalRefusedRow)
    assert row.body.why == "Full."
    assert row.body.proposer.micro_dollars == COST


# Before the call.


def test_the_steps_before_the_call_change_nothing(kit: Proposing) -> None:
    async def snapshot() -> tuple[object, ...]:
        files = sorted(
            (str(path), path.read_bytes())
            for path in kit.configs_folder.rglob("*")
            if path.is_file()
        )
        return (files, await kit.rollout.rows(), await kit.bench.ledger.rows())

    before = asyncio.run(snapshot())
    seen: list[tuple[object, ...]] = []

    async def at_call() -> None:
        seen.append(await snapshot())

    kit.at_call = at_call
    kit.script(proposal())
    assert kit.propose() == 0, kit.said()
    assert seen == [before]


def requested(kit: Proposing, *words: str) -> int:
    parser = argparse.ArgumentParser()
    add_loop_parts(parser)
    args = parser.parse_args(["request", TYPE, *words])
    kit.out.truncate(0)
    kit.out.seek(0)
    return asyncio.run(loop_command(args, kit.parts()))


def test_the_request_printed_is_the_one_propose_sends(kit: Proposing) -> None:
    rows, ledger, stored = (
        kit.rows(),
        asyncio.run(kit.bench.ledger.rows()),
        kit.stored(),
    )
    assert requested(kit, "--surface", "skill", "--target", "read-first") == 0
    printed = kit.out.getvalue()
    # No model was built or called, and nothing was written.
    assert (kit.built, kit.requests) == (0, [])
    assert (kit.rows(), asyncio.run(kit.bench.ledger.rows())) == (rows, ledger)
    assert kit.stored() == stored
    kit.script(proposal())
    assert kit.propose() == 0, kit.said()
    (request,) = kit.requests
    assert json.loads(printed) == to_plain(request)


def test_the_request_is_printed_with_its_text_as_typed(kit: Proposing) -> None:
    # Escaped text would be hard to read, and reading is the whole point.
    typed = SKILL + "Lis d'abord le fichier, ça aide.\n"
    kit.append(override(kit.put(with_skill(kit.record, text=typed)), kit.active))
    assert requested(kit, "--surface", "skill", "--target", "read-first") == 0
    assert "ça aide" in kit.out.getvalue()


def test_a_request_propose_would_refuse_is_refused_and_not_printed(
    kit: Proposing,
) -> None:
    for case in kit.cases[:2]:
        assert kit.tag_id(case, "made-up-other") == 0
    assert requested(kit, "--surface", "skill", "--target", "read-first") == 1
    assert "needs 5 to 10 cases of the type, not 4" in kit.said()
    assert kit.out.getvalue() == ""


@pytest.mark.parametrize(
    ("target", "surface", "said"),
    [
        ("../checks/x", "skill", "the skill target: the name '../checks/x'"),
        ("send_money", "tool_description", "no tool named 'send_money'"),
    ],
)
def test_a_target_out_of_reach_is_refused_before_any_call(
    kit: Proposing, target: str, surface: Any, said: str
) -> None:
    kit.script(proposal())
    rows = kit.rows()
    assert kit.propose(target, surface) == 1
    assert said in kit.said()
    assert kit.built == 0
    assert kit.rows() == rows


def test_a_target_longer_than_the_ledger_keeps_is_refused_before_any_call(
    kit: Proposing,
) -> None:
    # A skill's name may have 64 characters, and the ledger keeps 40.
    kit.script(proposal())
    rows = kit.rows()
    assert kit.propose("a" * 41) == 1
    assert "the skill target 'aaaa" in kit.said()
    assert kit.built == 0
    assert kit.rows() == rows
    assert kit.stored() == {kit.active}


def test_too_few_usable_cases_are_refused_before_any_call(kit: Proposing) -> None:
    for case in kit.cases[:2]:
        assert kit.tag_id(case, "made-up-other") == 0
    kit.script(proposal())
    rows = kit.rows()
    assert kit.propose() == 1
    assert "needs 5 to 10 cases of the type, not 4" in kit.said()
    assert kit.built == 0
    assert kit.rows() == rows


def test_no_config_in_use_is_refused(tmp_path: Path) -> None:
    loop = Loop(tmp_path)
    assert asyncio.run(propose(loop.parts(), TYPE, "skill", "read-first")) == 1
    assert "No settings are in use yet" in loop.said()
    assert loop.rows() == []


def test_a_key_that_cannot_be_read_stops_it_with_nothing_written(
    kit: Proposing,
) -> None:
    kit.models = lambda config: Failure(
        kind="needs_user", effect="none", message="No made-up key.", source="test"
    )
    rows = kit.rows()
    assert kit.propose() == 1
    assert kit.said() == "No made-up key.\n"
    assert kit.rows() == rows


# Earlier tries.


def test_a_refused_proposal_is_shown_only_as_refused(kit: Proposing) -> None:
    kit.script(answer("No."), proposal())
    assert kit.propose() == 1
    assert kit.propose() == 0, kit.said()
    (earlier,) = kit.body()["earlier"]
    assert earlier == {
        "surface": "skill",
        "target": "read-first",
        "reached": "refused",
        "reason": None,
        "diff": None,
    }


def test_a_models_candidate_is_shown_with_its_change(kit: Proposing) -> None:
    kit.script(proposal(), proposal(new_text=SKILL + "Made-up.\n"))
    assert kit.propose() == 0, kit.said()
    assert kit.propose() == 0, kit.said()
    (earlier,) = kit.body()["earlier"]
    assert earlier["reason"] == "Runs of this kind wrote before they read the log."
    assert earlier["reached"] == "waiting"
    assert earlier["diff"].startswith("--- parent/skills/read-first/SKILL.md\n")
    assert "+Then read the made-up log once more.\n" in earlier["diff"]


def how_it_ended(way: str, child: str, active: str) -> list[RolloutRow]:
    """Give the rows after the first override that end the child's try that way."""
    # Each made-up rollout starts with its own first override.
    if way == "promoted":
        return whole_rollout(child, active)[1:]
    if way == "reverted":
        return [*whole_rollout(child, active)[1:], reverted(active, child)]
    if way == "withdrawn":
        return [*in_share(child, active)[1:], withdrawn(child)]
    return [candidate(child, active), override(child, active, candidate=child)]


@pytest.mark.parametrize(
    ("way", "reached", "child_in_use"),
    [
        ("promoted", "promoted", True),
        ("reverted", "reverted", False),
        ("withdrawn", "withdrawn", False),
        ("overridden", "promoted", True),
    ],
)
def test_a_candidate_says_how_far_it_got(
    kit: Proposing, way: str, reached: str, child_in_use: bool
) -> None:
    text = SKILL + "Made-up step.\n"
    child = kit.put(with_skill(kit.record, text=text))
    kit.append(*how_it_ended(way, child, kit.active))
    # The proposal is made from whichever config is now in use.
    in_use = child if child_in_use else kit.active
    kit.script(proposal(replaces_sha256=sha256(text if child_in_use else SKILL)))
    assert kit.propose() == 0, kit.said()
    row = kit.new_rows()[-1]
    assert isinstance(row, CandidateRow)
    assert row.body.parent == in_use
    (earlier,) = kit.body()["earlier"]
    assert earlier["reached"] == reached


def test_an_earlier_candidate_whose_config_is_lost_stops_it(kit: Proposing) -> None:
    kit.append(candidate("f" * 64, kit.active))
    kit.script(proposal())
    assert kit.propose() == 1
    assert "f" * 64 in kit.said()
    assert kit.built == 0


# What never reaches the proposer.


def test_nothing_of_a_held_out_task_reaches_the_proposer(kit: Proposing) -> None:
    held_out = kit.held_out()
    # A held-out experiment, every trial failed, with its run sets and decision.
    bench = kit.bench
    bench.passes = lambda job, task, n: False
    sides = (bench.baseline, bench.candidate)
    plan = plan_experiment(
        bench.parts(), "exp-canary7", bench.baseline, sides, "held_out", ""
    )
    assert asyncio.run(plan) == 0
    ran = run_experiment(bench.parts(), "exp-canary7", bench.baseline)
    assert asyncio.run(ran) == 0
    # A case a held-out task was made from.
    events = kit.run_of(1)
    events[0] = said(1, "SOURCE-MARK fix the made-up file.")
    kit.write_trial(1, events)
    assert asyncio.run(record_source(kit.parts(), held_out[0], [kit.case(1)])) == 0
    # Earlier candidates whose text must not reach it, and one whose text may.
    add_earlier_candidates(kit)
    kit.script(proposal())
    assert kit.propose() == 0, kit.said()
    sent = kit.sent()
    for marker in (
        "SOURCE-MARK",
        "canary7",
        "AGENT-MARK",
        "agent-mark-skill",
        "OUTSIDE-MARK",
        "KEPT-MARK",
        "REFUSED-MARK",
        kit.case(1),
        *held_out,
    ):
        assert marker not in sent, marker
    # What may be shown is there, so a leak would be seen.
    assert "SAFE-SHOWN" in sent
    assert "Attempt 2." in sent
    # Newest first; a name the proposer does not have is not shown either.
    assert [one["target"] for one in kit.body()["earlier"]] == [
        "read-first",
        "[another file]",
        "[another file]",
        "[another file]",
        "safe-skill",
    ]


def test_what_a_model_here_proposed_is_not_shown_to_one_elsewhere(
    kit: Proposing,
) -> None:
    for name in ("frontier", "local", "a-model-gone-since"):
        text = SKILL.replace("read-first", f"by-{name}")
        row = candidate(kit.put(with_skill(kit.record, f"by-{name}", text)), kit.active)
        body = dataclasses.replace(
            row.body,
            target=f"by-{name}",
            failure_type=TYPE,
            cases=(),
            proposer=Proposer("model", name, 1, 1, 1),
        )
        kit.append(dataclasses.replace(row, body=body))
    kit.script(proposal())
    assert kit.propose() == 0, kit.said()
    assert "by-frontier" in kit.sent()
    assert "by-local" not in kit.sent() and "by-a-model" not in kit.sent()


def add_earlier_candidates(kit: Proposing) -> None:
    """Add earlier tries of the type, each with a marker that must not be sent."""
    model = Proposer("model", "frontier", 1, 1, 1)
    agent = Proposer("agent", None, 0, 0, 0)
    you = Proposer("you", None, 0, 0, 0)

    def made(
        name: str, line: str, proposer: Proposer, reason: str, **body: Any
    ) -> RolloutRow:
        text = SKILL.replace("name: read-first", f"name: {name}") + line + "\n"
        fields: dict[str, Any] = {
            "candidate": kit.put(with_skill(kit.record, name, text)),
            "parent": kit.active,
            "surface": "skill",
            "target": name,
            "replaces_sha256": None,
            "failure_type": TYPE,
            "cases": (),
            "proposer": proposer,
            "reason": reason,
            "from_outside": False,
            "unmeasured": False,
            "check_note": None,
            **body,
        }
        return CandidateRow(
            kind="candidate",
            row_id=kit.ids.new_id(),
            at=AT,
            by="command",
            code_revision="5" * 40,
            body=CandidateBody(**fields),
        )

    refused = ProposalRefusedRow(
        kind="proposal_refused",
        row_id=kit.ids.new_id(),
        at=AT,
        by="command",
        code_revision="5" * 40,
        body=ProposalRefusedBody(
            failure_type=TYPE,
            surface="skill",
            target="read-first",
            cases=(),
            proposer=model,
            why="REFUSED-MARK why.",
        ),
    )
    kit.append(
        made("safe-skill", "Made-up.", you, "SAFE-SHOWN reason."),
        made("agent-mark-skill", "AGENT-MARK", agent, "AGENT-MARK reason."),
        made(
            "outside-skill",
            "OUTSIDE-MARK",
            model,
            "OUTSIDE-MARK reason.",
            from_outside=True,
        ),
        made(
            "kept-skill",
            "KEPT-MARK",
            model,
            "KEPT-MARK reason.",
            cases=(kit.case(1),),
        ),
        refused,
    )


# The command line.


class NeverRead:
    """A store of secrets that fails the test when the key is read."""

    def get(self, name: str) -> Secret | Failure:
        raise AssertionError(f"the secret {name} was read")

    def put(self, name: str, value: Secret) -> None | Failure:
        raise AssertionError(f"the secret {name} was written")

    def remove(self, name: str) -> None | Failure:
        raise AssertionError(f"the secret {name} was removed")


def test_only_a_command_that_builds_a_model_reads_the_key(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    settings = str(settings_file(tmp_path))
    assert main(["--config", settings, "loop", "failures"], NeverRead()) == 0
    # With no config in use, it stops before any model is built.
    command = ["loop", "propose", TYPE, "--surface", "skill", "--target", "read-first"]
    assert main(["--config", settings, *command], NeverRead()) == 1
    assert "No settings are in use yet" in capsys.readouterr().err


def test_a_proposal_may_change_only_a_skill_or_a_tool_description(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = str(settings_file(tmp_path))
    command = ["loop", "propose", TYPE, "--surface", "instructions", "--target", "x"]
    with pytest.raises(SystemExit):
        main(["--config", settings, *command], NeverRead())
    assert "invalid choice: 'instructions'" in capsys.readouterr().err


def test_the_loops_models_read_the_key_from_the_store_given(tmp_path: Path) -> None:
    settings = settings_file(tmp_path)
    bench = load_bench_settings(BENCH / "bench.toml", tmp_path / "home")
    assert not isinstance(bench, Failure)
    config = load_config(settings)
    missing = loop_parts(settings, bench_parts(bench, VERSION, FakeSecrets({})))
    found = missing.models(config)
    assert isinstance(found, Failure)
    assert found.message.endswith(add_key(KEY_NAME))
    keyed = loop_parts(
        settings, bench_parts(bench, VERSION, FakeSecrets({KEY_NAME: "made-up-key"}))
    )
    models = keyed.models(config)
    assert not isinstance(models, Failure)
    assert set(models.clients) == {"frontier"}

    async def close() -> None:
        await models.close()

    asyncio.run(close())


def test_the_key_is_not_read_for_a_config_with_only_models_on_this_mac(
    tmp_path: Path,
) -> None:
    models_at = GOOD.index("[[models]]")
    routes_at = GOOD.index("[[routes]]")
    routes = GOOD[routes_at:].replace('models = ["frontier"]', 'models = ["local"]')
    text = GOOD[:models_at] + LOCAL.lstrip() + "\n" + routes
    settings = settings_file(tmp_path, text)
    bench = load_bench_settings(BENCH / "bench.toml", tmp_path / "home")
    assert not isinstance(bench, Failure)
    parts = loop_parts(settings, bench_parts(bench, VERSION, NeverRead()))
    models = parts.models(load_config(settings))
    assert not isinstance(models, Failure)
    assert set(models.clients) == {"local"}

    async def close() -> None:
        await models.close()

    asyncio.run(close())


def test_only_the_ten_newest_usable_cases_are_sent(kit: Proposing) -> None:
    more = ("made-up-loose-third", "made-up-loose-fourth")
    for run_set in more:
        loose = run_loose(
            kit.bench.parts(), run_set, HARNESS, (), kit.bench.baseline, "", GATE
        )
        assert asyncio.run(loose) == 0
        for attempt in (1, 2, 3):
            kit.write_trial(attempt, kit.run_of(attempt), run_set)
    for run_set in more:
        for attempt in (1, 2, 3):
            assert kit.tag_id(kit.case(attempt, run_set), TYPE) == 0
    newest = kit.newest_first()
    assert len(newest) == 12
    kit.script(proposal())
    assert kit.propose() == 0, kit.said()
    assert [case["case"] for case in kit.body()["cases"]] == list(newest[:10])
    row = kit.new_rows()[-1]
    assert row.body.cases == newest[:10]


def test_earlier_tries_of_another_type_are_not_shown(kit: Proposing) -> None:
    other = ProposalRefusedRow(
        kind="proposal_refused",
        row_id=kit.ids.new_id(),
        at=AT,
        by="command",
        code_revision="5" * 40,
        body=ProposalRefusedBody(
            failure_type="made-up-other",
            surface="skill",
            target="read-first",
            cases=(),
            proposer=Proposer("model", "frontier", 1, 1, 1),
            why="Made-up.",
        ),
    )
    kit.append(other)
    kit.script(proposal())
    assert kit.propose() == 0, kit.said()
    assert kit.body()["earlier"] == []


def test_a_tool_is_shown_with_the_description_the_config_gives_it(
    kit: Proposing,
) -> None:
    described = changed(
        kit.record, "tool_descriptions", to={"read_file": "Made-up reading."}
    )
    kit.append(override(kit.put(described), kit.active))
    kit.script(
        proposal(
            surface="tool_description",
            target="read_file",
            new_text="Read it.",
            replaces_sha256=sha256("Made-up reading."),
        )
    )
    assert kit.propose("read_file", "tool_description") == 0, kit.said()
    tools = {tool["name"]: tool["description"] for tool in kit.body()["tools"]}
    assert tools["read_file"] == "Made-up reading."
    assert kit.body()["current_text"] == "Made-up reading."
