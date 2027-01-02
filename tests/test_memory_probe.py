"""`lamplighter memory probe` on a scripted model that answers only from what it sees.

The model answers a question when its fact is in the request, from the
memory index or a recall result, and says UNKNOWN otherwise, so a grade
shows what the store gave the run.
"""

import asyncio
import dataclasses
import io
import json
import shutil
from pathlib import Path

import pytest

from lamplighter.adapters import CountingIds, FakeExecutor, ScriptedReply, SystemClock
from lamplighter.adapters.builtin_tools import (
    BuiltinTools,
    closed_web,
    open_work_folder,
)
from lamplighter.adapters.memory_files import FileMemoryStore
from lamplighter.app.chat import Stores, Tooling
from lamplighter.app.config import Config, load_config
from lamplighter.app.main import sqlite_stores
from lamplighter.app.memory_probe import ProbeParts, ProbeRequest, run_probes
from lamplighter.app.model_set import ModelSet
from lamplighter.app.probe_set import ProbeSet, load_probe_set
from lamplighter.core.harness_texts import EXPLORE_SYSTEM
from lamplighter.ports import (
    BlobStore,
    Failure,
    ModelRequest,
    TextPart,
    ToolCallPart,
    ToolResultPart,
    Usage,
)
from tests.memory_kit import YOU, by_command
from tests.model_by_request import ModelByRequest
from tests.redaction_kit import NO_SECRETS
from tests.test_bench_trial import quick_settings
from tests.tooling_kit import ENDED_WELL

USAGE = Usage(input_uncached=100, cache_read=0, cache_write=0, output=20)
# The made-up facts of the seed, each with the question that asks it.
FACTS = {
    "What is my sister called?": "Sam's sister is called Maya.",
    "Who is my boss at work?": "Sam's manager at work is Helen Price.",
    "Which city do I live in?": "Sam lives in Leeds now.",
}
OLD_CITY = "Sam lives in Manchester."
SET = """
made_up = {made_up}

[[probes]]
id = "sister"
kind = "listed"
question = "What is my sister called?"
expect = ["maya"]

[[probes]]
id = "boss"
kind = "recalled"
question = "Who is my boss at work?"
expect = ["helen"]

[[probes]]
id = "city"
kind = "updated"
question = "Which city do I live in?"
expect = ["leeds"]
forbid = ["manchester"]

[[probes]]
id = "blood"
kind = "unknown"
question = "What is my blood type?"
"""


def seen(request: ModelRequest) -> str:
    """Everything the request shows the model: the system texts and each result."""
    results = [
        part.text
        for message in request.messages
        for part in message.parts
        if isinstance(part, ToolResultPart)
    ]
    return "\n".join([*request.system, *results])


def question(request: ModelRequest) -> str:
    first = request.messages[0].parts[0]
    assert isinstance(first, TextPart)
    return first.text.split("\n")[0]


def oracle(request: ModelRequest) -> ScriptedReply:
    """Answer from what is seen. The boss question first asks recall, once."""
    asked = question(request)
    called = any(
        isinstance(part, ToolResultPart)
        for message in request.messages
        for part in message.parts
    )
    if asked.startswith("Who is my boss") and not called:
        recall = ToolCallPart(id="c1", name="recall", arguments={"query": "boss work"})
        return ScriptedReply((recall,), "tool_calls", USAGE)
    fact = FACTS.get(asked)
    answer = fact if fact is not None and fact in seen(request) else "UNKNOWN"
    return ScriptedReply((TextPart(text=answer),), "end", USAGE)


class Probing:
    """A probe set in a folder, the parts of a run, and what the model was asked."""

    def __init__(self, tmp_path: Path, made_up: bool = True) -> None:
        self.tmp = tmp_path
        self.folder = tmp_path / "attempts"
        self.folder.mkdir(mode=0o700)
        self.results = tmp_path / "results"
        self.results.mkdir()
        self.set_file = tmp_path / "set" / "probes.toml"
        self.set_file.parent.mkdir()
        self.set_file.write_text(SET.format(made_up=str(made_up).lower()))
        self.seed = self.set_file.parent / "seed"
        self.seed.mkdir()
        self.model = ModelByRequest(oracle)
        # The attempts' tools built and not yet closed.
        self.tools_open = 0
        self.errors = io.StringIO()
        self.out = io.StringIO()
        # In a folder of its own, since a tool folder may not lie in the
        # settings file's folder.
        settings = tmp_path / "settings" / "lamplighter.toml"
        settings.parent.mkdir()
        settings.write_text(quick_settings())
        own_store = tmp_path / "your-store"
        self.config = dataclasses.replace(
            load_config(settings),
            store=dataclasses.replace(load_config(settings).store, dir=str(own_store)),
        )

    def seeded(self, *extra: object) -> None:
        made = self.tmp / "made"
        store = FileMemoryStore(made)
        old = by_command("m-0000000000c1", OLD_CITY, status="replaced")
        new = by_command(
            "m-0000000000c2", FACTS["Which city do I live in?"], replaces=old.id
        )
        items = [
            by_command("m-0000000000a1", FACTS["What is my sister called?"]),
            by_command("m-0000000000b1", FACTS["Who is my boss at work?"]),
            dataclasses.replace(old, replaced_by=new.id),
            new,
            *extra,
        ]
        for each in items:
            assert asyncio.run(store.put(each, YOU)) is None  # type: ignore[arg-type]
        for found in (made / "items").glob("*.md"):
            shutil.copyfile(found, self.seed / found.name)

    def parts(self) -> ProbeParts:
        clock = SystemClock()

        def open_store(folder: Path, config: Config) -> Stores | Failure:
            return sqlite_stores(folder, config, clock, NO_SECRETS)

        def tooling(config: Config):  # noqa: ANN202 - the builder's own type
            def build(blobs: BlobStore) -> Tooling:
                wall = FakeExecutor(Path(config.tools.work_dir), lambda c: ENDED_WELL)
                folder = open_work_folder(config.tools.work_dir)
                tools = BuiltinTools(
                    config.tools,
                    blobs,
                    wall,
                    clock,
                    closed_web(),
                    (),
                    work=folder,
                    copies=None,
                    pdf_wall=(),
                    images=None,
                )
                self.tools_open += 1

                def close() -> None:
                    folder.close()
                    self.tools_open -= 1

                return Tooling(tools, wall, close=close)

            return build

        async def close() -> None:
            pass

        return ProbeParts(
            clock=clock,
            ids=CountingIds(),
            code_revision="5" * 40,
            open_store=open_store,
            tooling=tooling,
            models=lambda config: ModelSet(
                {entry.name: self.model for entry in config.models}, {}, close
            ),
            memory_at=FileMemoryStore,
            out=self.out,
            errors=self.errors,
        )

    def run(self, arm: str = "on", attempts: int = 1, **changes: object) -> int:
        probe_set = load_probe_set(self.set_file)
        assert isinstance(probe_set, ProbeSet), probe_set
        request = ProbeRequest(
            probe_set=probe_set,
            config=self.config,
            arm=arm,  # type: ignore[arg-type]
            attempts=attempts,
            folder=self.folder,
            results=self.results,
            budget_micro_dollars=10_000_000,
        )
        request = dataclasses.replace(request, **changes)  # type: ignore[arg-type]
        return asyncio.run(run_probes(self.parts(), request))

    def written(self) -> dict[str, object]:
        (found,) = self.results.glob("probe-*.json")
        return json.loads(found.read_text())

    def by_id(self) -> dict[str, dict[str, object]]:
        results = self.written()["results"]
        assert isinstance(results, list)
        return {result["id"]: result for result in results}  # type: ignore[index]


def test_with_memory_on_each_kind_is_graded_from_the_reply(tmp_path: Path) -> None:
    probing = Probing(tmp_path)
    probing.seeded()
    assert probing.run("on") == 0
    results = probing.by_id()
    assert {name: result["pass"] for name, result in results.items()} == {
        "sister": True,
        "boss": True,
        "city": True,
        "blood": True,
    }
    assert results["boss"]["recall_calls"] == 1
    assert results["boss"]["queries"] == ["boss work"]
    assert results["sister"]["recall_calls"] == 0
    assert results["sister"]["reply"] == FACTS["What is my sister called?"]
    assert results["blood"]["reply"] == "UNKNOWN"
    assert all(result["run_reason"] == "done" for result in results.values())
    written = probing.written()
    assert written["arm"] == "on" and written["made_up"] is True
    assert written["passes"] == {
        kind: {"passed": 1, "of": 1}
        for kind in ("listed", "recalled", "updated", "unknown")
    }
    lines = probing.out.getvalue().splitlines()
    assert lines[0].startswith(
        "Memory on: listed 1 of 1, recalled 1 of 1, updated 1 of 1, unknown 1 of 1."
        " Cost $"
    )
    assert lines[1].startswith(f"Results: {probing.results}/probe-on-")


def test_with_memory_off_the_store_starts_with_no_item(tmp_path: Path) -> None:
    probing = Probing(tmp_path)
    probing.seeded()
    assert probing.run("off") == 0
    results = probing.by_id()
    assert [results[name]["pass"] for name in ("sister", "boss", "city")] == [
        False,
        False,
        False,
    ]
    assert results["blood"]["pass"] is True
    # Memory is on in both arms: the tools are listed, and the index is empty.
    for request in probing.model.requests:
        assert "recall" in [tool.name for tool in request.tools]
        assert "Maya" not in "\n".join(request.system)


def test_the_seed_is_in_the_index_only_with_memory_on(tmp_path: Path) -> None:
    probing = Probing(tmp_path)
    probing.seeded()
    assert probing.run("on") == 0
    first = probing.model.requests[0]
    assert FACTS["What is my sister called?"] in "\n".join(first.system)
    # A replaced item is out of use, so no run sees it.
    assert all(OLD_CITY not in seen(request) for request in probing.model.requests)


def test_a_set_of_your_own_keeps_no_reply_and_no_query(tmp_path: Path) -> None:
    probing = Probing(tmp_path, made_up=False)
    probing.seeded()
    assert probing.run("on") == 0
    for result in probing.by_id().values():
        assert "reply" not in result and "queries" not in result
    text = next(probing.results.glob("probe-*.json")).read_text()
    for words in ("Maya", "Helen", "Leeds", "boss work"):
        assert words not in text


def test_every_attempt_has_a_store_of_its_own_and_none_is_kept(
    tmp_path: Path,
) -> None:
    probing = Probing(tmp_path)
    probing.seeded()
    assert probing.run("on", attempts=2) == 0
    attempts = [result["attempt"] for result in probing.written()["results"]]  # type: ignore[union-attr]
    assert attempts == [1, 1, 1, 1, 2, 2, 2, 2]
    # Each session is new: its first request holds the one question alone.
    firsts = [r for r in probing.model.requests if len(r.messages) == 1]
    assert len(firsts) == 8
    assert list(probing.folder.iterdir()) == []
    assert not Path(probing.config.store.dir).exists()
    # One process runs every attempt, so each closed its tools as it ended.
    assert probing.tools_open == 0


def test_a_kept_seed_item_stops_the_run_before_any_model_call(
    tmp_path: Path,
) -> None:
    probing = Probing(tmp_path)
    probing.seeded(
        by_command("m-0000000000d1", "Sam sees a therapist.", kept_here=True)
    )
    assert probing.run("on") == 1
    assert probing.errors.getvalue() == (
        "The seed item m-0000000000d1 is kept on this Mac. A probe set's"
        " seed holds no such fact, since its runs go to the model in the settings.\n"
    )
    assert probing.model.requests == []
    assert list(probing.results.iterdir()) == []
    assert list(probing.folder.iterdir()) == []


def test_a_seed_file_the_store_passes_over_stops_the_run(tmp_path: Path) -> None:
    probing = Probing(tmp_path)
    probing.seeded()
    (probing.seed / "m-0000000000e1.md").write_text("not an item\n")
    assert probing.run("off") == 1
    said = probing.errors.getvalue()
    assert said.startswith("The seed has files the store passes over:\n")
    assert "m-0000000000e1" in said
    assert probing.model.requests == []


def test_settings_with_memory_off_are_refused(tmp_path: Path) -> None:
    probing = Probing(tmp_path)
    probing.seeded()
    off = dataclasses.replace(
        probing.config,
        memory=dataclasses.replace(probing.config.memory, enabled=False),
    )
    assert probing.run("off", config=off) == 1
    assert "runs with memory enabled in both arms" in probing.errors.getvalue()
    assert probing.model.requests == []


def with_own_files(config: Config) -> Config:
    # As if the settings' own folder held an AGENTS.md of yours.
    own = dataclasses.replace(config.own, files=(("AGENTS.md", "a" * 64),))
    return dataclasses.replace(config, own=own)


def test_a_made_up_set_with_settings_that_read_your_folder_is_refused(
    tmp_path: Path,
) -> None:
    # Its results keep each reply, which could repeat words of yours.
    probing = Probing(tmp_path)
    probing.seeded()
    assert probing.run("on", config=with_own_files(probing.config)) == 1
    assert probing.errors.getvalue() == (
        "A made-up probe set keeps each reply in its results, so its settings"
        " must read nothing from your own folder, and these read 1 files from"
        f" {probing.config.context.own_dir}. Use bench/memory/lamplighter.toml.\n"
    )
    assert probing.model.requests == []


def test_a_set_of_your_own_may_read_your_folder(tmp_path: Path) -> None:
    probing = Probing(tmp_path, made_up=False)
    probing.seeded()
    assert probing.run("on", config=with_own_files(probing.config)) == 0


def unpriced_first(request: ModelRequest) -> ScriptedReply:
    """Read a note with no price on the first reply, then answer as the oracle."""
    called = any(
        isinstance(part, ToolResultPart)
        for message in request.messages
        for part in message.parts
    )
    if not called:
        note = ToolCallPart(id="c0", name="recall", arguments={"query": "note"})
        # A count the model left out leaves the reply with no price.
        unknown = dataclasses.replace(USAGE, cache_read=None)
        return ScriptedReply((note,), "tool_calls", unknown)
    return oracle(request)


def test_a_run_with_a_reply_of_no_price_still_counts_the_priced_ones(
    tmp_path: Path,
) -> None:
    probing = Probing(tmp_path)
    probing.seeded()
    probing.model = ModelByRequest(unpriced_first)
    assert probing.run("on", budget_micro_dollars=1) == 1
    # The first run cost something, so no second run started.
    (first,) = probing.by_id().values()
    assert isinstance(first["micro_dollars"], int) and first["micro_dollars"] > 0
    assert first["priced"] is False
    assert probing.written()["priced"] is False
    assert "Cost at least $" in probing.out.getvalue()


def test_no_run_starts_once_the_budget_is_spent(tmp_path: Path) -> None:
    probing = Probing(tmp_path)
    probing.seeded()
    assert probing.run("on", budget_micro_dollars=1) == 1
    assert list(probing.by_id()) == ["sister"]
    assert probing.errors.getvalue().startswith("Stopped: the runs so far cost $")
    assert probing.out.getvalue().startswith(
        "Memory on: listed 1 of 1, recalled 0 of 0"
    )


@pytest.mark.parametrize("arm", ["on", "off"])
def test_your_own_store_is_never_made_or_read(tmp_path: Path, arm: str) -> None:
    probing = Probing(tmp_path)
    probing.seeded()
    assert probing.run(arm) == 0
    assert not Path(probing.config.store.dir).exists()


def test_a_question_the_run_asks_is_answered_by_code_so_no_probe_waits(
    tmp_path: Path,
) -> None:
    probing = Probing(tmp_path)
    probing.seeded()

    def shell_first(request: ModelRequest) -> ScriptedReply:
        if len(request.messages) == 1:
            # A command that changes a file, which no rule of the settings allows.
            line = {"command": "touch made-up.txt"}
            run = ToolCallPart(id="c1", name="shell", arguments=line)
            return ScriptedReply((run,), "tool_calls", USAGE)
        return oracle(request)

    probing.model = ModelByRequest(shell_first)
    assert probing.run("on") == 0
    assert probing.by_id()["sister"]["pass"] is True


def test_a_probe_run_can_start_an_explorer(tmp_path: Path) -> None:
    probing = Probing(tmp_path)
    probing.seeded()

    def explore_first(request: ModelRequest) -> ScriptedReply:
        if EXPLORE_SYSTEM in request.system:
            return ScriptedReply((TextPart(text="Found it."),), "end", USAGE)
        if len(request.messages) == 1:
            call = ToolCallPart(id="c1", name="explore", arguments={"task": "Look."})
            return ScriptedReply((call,), "tool_calls", USAGE)
        return oracle(request)

    probing.model = ModelByRequest(explore_first)
    assert probing.run("on") == 0
    asked = probing.model.requests
    assert any(EXPLORE_SYSTEM in request.system for request in asked)
    # The child's report reached the parent, so the child's tools were built.
    assert any("Found it." in str(request.messages[-1]) for request in asked)
    assert probing.by_id()["sister"]["pass"] is True


def test_a_store_that_cannot_open_stops_the_run_and_its_results_are_written(
    tmp_path: Path,
) -> None:
    probing = Probing(tmp_path)
    probing.seeded()
    parts = probing.parts()
    broken = Failure("unavailable", "none", "The made-up store is locked.", "s")

    def open_store(folder: Path, config: Config) -> Stores | Failure:
        return broken

    stopping = dataclasses.replace(parts, open_store=open_store)
    probe_set = load_probe_set(probing.set_file)
    assert isinstance(probe_set, ProbeSet)
    request = ProbeRequest(
        probe_set, probing.config, "on", 1, probing.folder, probing.results, 10**7
    )
    assert asyncio.run(run_probes(stopping, request)) == 1
    assert probing.errors.getvalue() == "The made-up store is locked.\n"
    assert probing.written()["results"] == []
    assert list(probing.folder.iterdir()) == []
    assert probing.model.requests == []


def test_an_attempt_folder_inside_the_settings_folder_is_refused(
    tmp_path: Path,
) -> None:
    probing = Probing(tmp_path)
    probing.seeded()
    inside = Path(probing.config.settings_dir) / "attempts"
    inside.mkdir(mode=0o700)
    with pytest.raises(ValueError, match="the settings file's folder or inside it"):
        probing.run("on", folder=inside)
    assert list(inside.iterdir()) == []
