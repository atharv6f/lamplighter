"""Tests for comparing a model on this Mac with the one in use, on the made-up bench."""

import asyncio
import dataclasses
from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path
from typing import cast

from lamplighter.app.bakeoff import append_step, empty_body
from lamplighter.app.compare_pair import Pair, in_use_of, pair_of, unshown_bytes
from lamplighter.app.comparison_record import comparisons_in
from lamplighter.app.config import Config, load_config
from lamplighter.app.model_compare import CompareParts, compare
from lamplighter.app.model_set import ModelSet
from lamplighter.app.model_settings import ModelEntry
from lamplighter.app.weights_source import WeightsSource
from lamplighter.bench import BakeoffRule, read_bakeoff_rule
from lamplighter.ports import (
    BakeoffBody,
    ExperimentLedger,
    Failure,
    HealthCheck,
    JsonObject,
    LedgerRow,
    ModelRequest,
    TextPart,
    Verdict,
    owner_wire,
)
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal
from tests.bakeoff_kit import GB, AnsweringModel, Bakeoff, Readings
from tests.ladder_kit import DOWN, SteeredHealth
from tests.link.test_model_comparisons import measures
from tests.run_history import History
from tests.test_capture_sources import MATCHED, answered_run, saved

TRIED = "made-up-tried"
TRIED_URL = "http://127.0.0.1:9940"
TRIED_WEIGHTS = "f" * 64
WEIGHTS_FOLDER = "~/lamplighter-models/weights/tried"
IN_USE_FOLDER = "~/lamplighter-models/weights/in-use"
# The made-up weights files' sizes, which differ so a mix-up shows.
TRIED_BYTES = 1_000
IN_USE_BYTES = 3_000
# Five made-up requests are in the bench's capture set.
REQUESTS = 5


class Told:
    """The comparison's progress as a list of lines, and a cancel flag to raise."""

    def __init__(self) -> None:
        self.lines: list[tuple[int | None, int | None, str | None]] = []
        self.cancel_asked = False
        self.cancel_at: tuple[str, int] | None = None

    async def step(self, done: int | None, of: int | None, line: str | None) -> None:
        self.lines.append((done, of, line))
        if self.cancel_at is not None and (line, done) == self.cancel_at:
            self.cancel_asked = True


class Comparing:
    """The made-up bench, the model in use, and a tried model beside it."""

    def __init__(self, tmp_path: Path) -> None:
        self.kit = Bakeoff(tmp_path)
        self.home = tmp_path / "home"
        weights = self.home / "lamplighter-models" / "weights" / "tried"
        weights.mkdir(parents=True)
        (weights / "tried.gguf").write_bytes(b"w" * TRIED_BYTES)
        in_use = self.home / "lamplighter-models" / "weights" / "in-use"
        in_use.mkdir(parents=True)
        (in_use / "in-use.gguf").write_bytes(b"w" * IN_USE_BYTES)
        self.tried_model = AnsweringModel(self.kit.clock)
        self.tried_health = SteeredHealth(DOWN)
        self.started: list[tuple[str, Path]] = []
        self.stopped = 0
        self.start_fails: Failure | None = None
        self.memory_bytes = 64 * GB
        self.kit.models = self.models
        self.config = with_tried(load_config(self.kit.settings))

    def parts(self) -> CompareParts:
        return CompareParts(
            measure=self.kit.measure(),
            start=self.start,
            home=self.home,
            memory_bytes=self.memory_bytes,
        )

    def rule(self) -> BakeoffRule:
        found = self.kit.parts().rule()
        assert not isinstance(found, Failure), found
        return found

    def pair(self) -> Pair:
        found = pair_of(self.config, TRIED, self.rule(), self.home)
        assert isinstance(found, Pair), found
        return found

    def models(self, config: Config) -> ModelSet:
        async def close() -> None:
            self.kit.closed += 1

        by_name = {TRIED: self.tried_model}
        healths: dict[str, HealthCheck] = {TRIED: self.tried_health}
        clients = {e.name: by_name.get(e.name, self.kit.model) for e in config.models}
        health = {e.name: healths.get(e.name, self.kit.health) for e in config.models}
        return ModelSet(clients, health, close)

    async def start(
        self, name: str, weights: Path, health: HealthCheck
    ) -> Callable[[], Awaitable[None]] | Failure:
        assert health is self.tried_health
        if self.start_fails is not None:
            return self.start_fails
        self.started.append((name, weights))
        self.tried_health.answer = None

        async def stop() -> None:
            self.stopped += 1
            self.tried_health.answer = DOWN

        return stop

    def compare(self, told: Told | None = None) -> JsonValue | Refusal:
        return asyncio.run(compare(self.parts(), self.pair(), told or Told()))

    def candidates(self) -> list[BakeoffBody]:
        return [s for s in self.kit.steps() if s.stage == "candidate"]

    def stages(self) -> list[str]:
        return [s.stage for s in self.kit.steps()]

    def shown_before(self) -> None:
        """Add a row of another model on the same server, which shows its behaviour."""
        rule = self.kit.steps()[-1]
        body = dataclasses.replace(
            empty_body("candidate", rule.rule_hash),
            capture_set_hash=rule.capture_set_hash,
            server="llama.cpp",
            server_version="llama.cpp b12826",
            model="made-up-27b",
            weights_sha256="2" * 64,
            hard=tuple(
                Verdict(name, True, "Made up.")
                for name in (
                    "broken_call_visible",
                    "prompt_over_window_caught",
                    "loopback_only",
                    "pinned",
                )
            ),
            criteria=measures(150, 400, 30_000, 20 * GB),
        )
        bakeoff = self.kit.parts()
        added = asyncio.run(append_step(bakeoff, "shown", body, "r" * 40))
        assert added is None, added


class FullDisk:
    """A book whose rows read and whose appends fail. Satisfies ExperimentLedger."""

    def __init__(self, inner: ExperimentLedger) -> None:
        self.inner = inner

    async def rows(self) -> Sequence[LedgerRow] | Failure:
        return await self.inner.rows()

    async def append(self, row: LedgerRow) -> Failure | None:
        return Failure(
            kind="fatal", effect="none", message="Made-up full disk.", source="t"
        )


def with_tried(config: Config) -> Config:
    """Give the config with a second model on this Mac, and both models' weights."""
    local = next(e for e in config.models if e.name == "local")
    assert local.local is not None
    in_use = dataclasses.replace(
        local,
        local=dataclasses.replace(
            local.local,
            weights=WeightsSource(
                "made-up/in-use-GGUF", "b" * 40, ("in-use.gguf",), IN_USE_FOLDER
            ),
        ),
    )
    server = dataclasses.replace(
        local.local,
        base_url=TRIED_URL,
        weights_sha256=TRIED_WEIGHTS,
        weights=WeightsSource(
            "made-up/tried-GGUF", "a" * 40, ("tried.gguf",), WEIGHTS_FOLDER
        ),
    )
    profile = dataclasses.replace(local.profile, window=114_688)
    tried = ModelEntry(TRIED, profile, None, server)
    models = tuple(in_use if e.name == "local" else e for e in config.models)
    return dataclasses.replace(config, models=(*models, tried))


def added_bytes(row: BakeoffBody) -> object:
    """Give the bytes a candidate row adds to its server's footprint."""
    memory = row.criteria["peak_memory"]
    assert isinstance(memory, dict), memory
    return memory["added_bytes"]


def result(found: object) -> JsonObject:
    assert isinstance(found, dict), found
    return cast(JsonObject, found)


def figures(found: JsonObject, measure: str) -> tuple[object, object]:
    rows = found["rows"]
    assert isinstance(rows, list)
    for row in rows:
        assert isinstance(row, dict)
        if row["measure"] == measure:
            return row["tried"], row["in_use"]
    raise AssertionError(measure)


# Which two models.


def test_the_model_in_use_is_the_first_on_this_mac_in_the_routes(
    tmp_path: Path,
) -> None:
    comparing = Comparing(tmp_path)
    found = in_use_of(comparing.config)
    assert found is not None and found.name == "local"
    frontier_only = dataclasses.replace(
        comparing.config,
        routes=tuple(
            dataclasses.replace(route, models=("frontier",))
            for route in comparing.config.routes
        ),
    )
    assert in_use_of(frontier_only) is None


def test_the_pair_is_sized_to_the_rule(tmp_path: Path) -> None:
    comparing = Comparing(tmp_path)
    pair = comparing.pair()
    for entry in (pair.tried, pair.in_use):
        assert (entry.profile.window, entry.profile.max_output) == (65_536, 16_000)
    assert (pair.tried.name, pair.in_use.name) == (TRIED, "local")


def refused_pair(comparing: Comparing, config: Config, name: str = TRIED) -> Refusal:
    found = pair_of(config, name, comparing.rule(), comparing.home)
    assert isinstance(found, Refusal), found
    return found


def changed_tried(config: Config, **fields: object) -> Config:
    tried = next(e for e in config.models if e.name == TRIED)
    assert tried.local is not None
    local_fields = {k: v for k, v in fields.items() if k != "window"}
    local = dataclasses.replace(tried.local, **local_fields)  # type: ignore[arg-type]
    profile = tried.profile
    if "window" in fields:
        profile = dataclasses.replace(profile, window=fields["window"])  # type: ignore[arg-type]
    changed = dataclasses.replace(tried, local=local, profile=profile)
    return dataclasses.replace(
        config,
        models=tuple(changed if e.name == TRIED else e for e in config.models),
    )


def in_use_counting_none(config: Config) -> Config:
    return changed_in_use(config, count="none")


def changed_in_use(config: Config, **fields: object) -> Config:
    local = next(e for e in config.models if e.name == "local")
    assert local.local is not None
    changed = dataclasses.replace(
        local,
        local=dataclasses.replace(local.local, **fields),  # type: ignore[arg-type]
    )
    return dataclasses.replace(
        config,
        models=tuple(changed if e.name == "local" else e for e in config.models),
    )


def test_a_model_that_cannot_be_compared_is_refused_saying_why(
    tmp_path: Path,
) -> None:
    comparing = Comparing(tmp_path)
    config = comparing.config
    cases = [
        (config, "made-up-none", "no_such", "No model of yours is named"),
        (config, "frontier", "bad_request", "does not run on this Mac"),
        (config, "local", "bad_request", "is the model in use"),
        (
            changed_tried(config, base_url="http://127.0.0.1:9931"),
            TRIED,
            "bad_request",
            "has the address of the model in use",
        ),
        (changed_tried(config, count="none"), TRIED, "bad_request", "cannot count"),
        (in_use_counting_none(config), TRIED, "bad_request", "local cannot count"),
        (
            changed_tried(config, window=32_768),
            TRIED,
            "bad_request",
            "holds 32,768 tokens, less than the rule's window of 65,536",
        ),
        (changed_tried(config, weights=None), TRIED, "bad_request", "names no weights"),
        (
            changed_in_use(config, weights=None),
            TRIED,
            "bad_request",
            "local names no weights",
        ),
    ]
    for given, name, reason, said in cases:
        found = refused_pair(comparing, given, name)
        assert (found.reason, said in found.message.text) == (reason, True), found


def test_weights_not_fetched_are_refused_with_the_command_to_fetch(
    tmp_path: Path,
) -> None:
    comparing = Comparing(tmp_path)
    for file in (comparing.home / "lamplighter-models" / "weights" / "tried").iterdir():
        file.unlink()
    (comparing.home / "lamplighter-models" / "weights" / "tried").rmdir()
    found = refused_pair(comparing, comparing.config)
    assert found.reason == "bad_request"
    assert f"lamplighter models fetch {TRIED}" in found.message.text


def test_weights_of_the_model_in_use_not_fetched_are_refused_too(
    tmp_path: Path,
) -> None:
    # Its memory counts the weights llama.cpp maps, so they must be here.
    comparing = Comparing(tmp_path)
    in_use = comparing.home / "lamplighter-models" / "weights" / "in-use"
    for file in in_use.iterdir():
        file.unlink()
    in_use.rmdir()
    found = refused_pair(comparing, comparing.config)
    assert found.reason == "bad_request"
    assert "lamplighter models fetch local" in found.message.text


def test_only_llama_cpp_weights_are_memory_its_footprint_leaves_out(
    tmp_path: Path,
) -> None:
    comparing = Comparing(tmp_path)
    in_use = next(e for e in comparing.config.models if e.name == "local")
    assert unshown_bytes(in_use, comparing.home) == IN_USE_BYTES
    assert in_use.local is not None
    for server in ("mlx-lm 0.32.2", "vllm-metal 0.34.0"):
        other = dataclasses.replace(
            in_use, local=dataclasses.replace(in_use.local, server=server)
        )
        assert unshown_bytes(other, comparing.home) == 0


def test_with_no_model_on_this_mac_in_use_there_is_nothing_to_compare(
    tmp_path: Path,
) -> None:
    comparing = Comparing(tmp_path)
    config = dataclasses.replace(
        comparing.config,
        routes=tuple(
            dataclasses.replace(route, models=("frontier",))
            for route in comparing.config.routes
        ),
    )
    assert refused_pair(comparing, config).reason == "no_local_model"


# The whole comparison.


def test_a_comparison_measures_both_and_writes_their_rows_and_its_own(
    tmp_path: Path,
) -> None:
    comparing = Comparing(tmp_path)
    comparing.kit.start()
    comparing.shown_before()
    told = Told()
    found = result(comparing.compare(told))
    assert comparing.stages() == [
        "rule",
        "candidate",
        "candidate",
        "candidate",
        "comparison",
    ]
    in_use, tried = comparing.candidates()[1:]
    assert (in_use.model, tried.model) == ("local", TRIED)
    assert tried.weights_sha256 == TRIED_WEIGHTS
    assert in_use.note.startswith("Measured on the server in use")
    assert tried.note == ""
    assert (added_bytes(in_use), added_bytes(tried)) == (IN_USE_BYTES, TRIED_BYTES)
    assert (
        tried.weights_source
        == f"https://huggingface.co/made-up/tried-GGUF at {'a' * 40}"
    )
    assert found["model"] == TRIED
    assert found["against"] == "local"
    assert found["verdict"] == "no_clear_difference"
    assert (found["requirements_met"], found["requirements"]) == (4, 4)
    assert figures(found, "usable_replies") == (40.0, 40.0)
    assert len(comparing.kit.model.requests) == REQUESTS
    assert len(comparing.tried_model.requests) == REQUESTS
    assert comparing.started == [
        (TRIED, comparing.home / "lamplighter-models" / "weights" / "tried")
    ]
    assert comparing.stopped == 1
    assert comparing.kit.awake == ["start", "stop"]
    assert (REQUESTS, REQUESTS, f"Asking {TRIED}.") in told.lines
    assert (REQUESTS, REQUESTS, "Asking local.") in told.lines


def test_the_result_is_the_newest_comparison_as_the_book_reads_it_back(
    tmp_path: Path,
) -> None:
    comparing = Comparing(tmp_path)
    comparing.kit.start()
    comparing.compare()
    comparing.config = changed_tried(comparing.config, weights_sha256="e" * 64)
    comparing.tried_model.fail_from = 0
    found = comparing.compare()
    newest, older = comparisons_in(comparing.kit.bench.rows())
    assert found == owner_wire.to_wire(newest)
    assert figures(result(found), "usable_replies")[0] == 0.0
    assert figures(result(owner_wire.to_wire(older)), "usable_replies")[0] == 40.0


def test_a_server_never_shown_safe_is_worse(tmp_path: Path) -> None:
    comparing = Comparing(tmp_path)
    comparing.kit.start()
    found = result(comparing.compare())
    assert found["verdict"] == "worse"
    assert found["requirements_met"] == 2


def test_a_model_in_use_that_fails_every_reply_makes_the_tried_one_better(
    tmp_path: Path,
) -> None:
    comparing = Comparing(tmp_path)
    comparing.kit.start()
    comparing.shown_before()
    comparing.kit.model.fail_from = 0
    found = result(comparing.compare())
    assert found["verdict"] == "better"
    assert figures(found, "usable_replies") == (40.0, 0.0)


def test_asking_again_reuses_both_rows_and_starts_no_server(tmp_path: Path) -> None:
    comparing = Comparing(tmp_path)
    comparing.kit.start()
    comparing.shown_before()
    first = result(comparing.compare())
    asked = (len(comparing.kit.model.requests), len(comparing.tried_model.requests))
    second = result(comparing.compare())
    assert comparing.stages().count("candidate") == 3
    assert comparing.stages().count("comparison") == 2
    assert asked == (
        len(comparing.kit.model.requests),
        len(comparing.tried_model.requests),
    )
    assert len(comparing.started) == 1
    assert second["verdict"] == first["verdict"]


def test_a_tried_model_with_other_weights_since_its_row_is_measured_again(
    tmp_path: Path,
) -> None:
    comparing = Comparing(tmp_path)
    comparing.kit.start()
    comparing.compare()
    comparing.config = changed_tried(comparing.config, weights_sha256="e" * 64)
    result(comparing.compare())
    tried = [c for c in comparing.candidates() if c.model == TRIED]
    assert [c.weights_sha256 for c in tried] == [TRIED_WEIGHTS, "e" * 64]
    assert len(comparing.started) == 2


def test_the_service_ending_mid_measure_stops_the_tried_server(
    tmp_path: Path,
) -> None:
    comparing = Comparing(tmp_path)
    comparing.kit.start()

    async def scene() -> None:
        task = asyncio.create_task(compare(comparing.parts(), comparing.pair(), Told()))
        while len(comparing.tried_model.requests) < 2:
            await asyncio.sleep(0)
        task.cancel()
        await asyncio.wait([task])

    asyncio.run(scene())
    assert comparing.stopped == 1
    assert comparing.kit.awake == ["start", "stop"]
    assert comparing.stages() == ["rule", "candidate"]


def test_a_cancel_part_way_writes_no_row_of_that_measure_and_stops_the_server(
    tmp_path: Path,
) -> None:
    comparing = Comparing(tmp_path)
    comparing.kit.start()
    told = Told()
    told.cancel_at = (f"Asking {TRIED}.", 2)
    found = comparing.compare(told)
    assert isinstance(found, Refusal), found
    assert comparing.stages() == ["rule", "candidate"]
    assert comparing.candidates()[0].model == "local"
    assert comparing.stopped == 1
    assert comparing.kit.awake == ["start", "stop"]
    assert len(comparing.tried_model.requests) < REQUESTS


def test_asked_again_after_a_cut_it_carries_on_from_the_rows_written(
    tmp_path: Path,
) -> None:
    comparing = Comparing(tmp_path)
    comparing.kit.start()
    told = Told()
    told.cancel_at = (f"Asking {TRIED}.", 2)
    comparing.compare(told)
    in_use_asked = len(comparing.kit.model.requests)
    found = result(comparing.compare())
    assert comparing.stages() == ["rule", "candidate", "candidate", "comparison"]
    assert len(comparing.kit.model.requests) == in_use_asked
    assert found["model"] == TRIED


def test_critical_memory_pressure_stops_the_comparison(tmp_path: Path) -> None:
    comparing = Comparing(tmp_path)
    comparing.kit.start()
    comparing.kit.pressure = Readings(1, 1, 4)
    found = comparing.compare()
    assert isinstance(found, Refusal), found
    assert found.reason == "local_model_down"
    assert "memory pressure reached level 4" in found.message.text
    assert "comparison" not in comparing.stages()
    assert comparing.stopped == len(comparing.started)


def test_weights_that_would_not_fit_beside_the_model_in_use_start_nothing(
    tmp_path: Path,
) -> None:
    comparing = Comparing(tmp_path)
    comparing.kit.start()
    comparing.memory_bytes = 20 * GB
    found = comparing.compare()
    assert isinstance(found, Refusal), found
    assert found.reason == "local_model_down"
    assert "20,000,000,000 bytes" in found.message.text
    assert "1,000 bytes" in found.message.text
    assert comparing.started == []
    assert comparing.stages() == ["rule"]


def test_the_model_in_use_holds_its_footprint_and_the_weights_it_maps(
    tmp_path: Path,
) -> None:
    # The footprint first reads 20 GB, which alone leaves room for the
    # tried weights; the 3,000 bytes llama.cpp maps for the model in use
    # take that room.
    comparing = Comparing(tmp_path)
    comparing.kit.start()
    comparing.memory_bytes = 20 * GB + IN_USE_BYTES
    found = comparing.compare()
    assert isinstance(found, Refusal), found
    assert f"local holds {20 * GB + IN_USE_BYTES:,} bytes" in found.message.text
    assert comparing.started == []


def test_an_unread_memory_of_the_model_in_use_starts_nothing(
    tmp_path: Path,
) -> None:
    comparing = Comparing(tmp_path)
    comparing.kit.start()
    comparing.kit.footprint = Readings(None)
    found = comparing.compare()
    assert isinstance(found, Refusal), found
    assert found.reason == "local_model_down"
    assert "memory of local could not be read" in found.message.text
    assert comparing.started == []


def test_a_row_the_book_refuses_fails_the_work_and_the_service_goes_on(
    tmp_path: Path,
) -> None:
    comparing = Comparing(tmp_path)
    comparing.kit.start()
    parts = comparing.parts()
    bakeoff = parts.measure.bakeoff
    full = dataclasses.replace(bakeoff.bench, ledger=FullDisk(bakeoff.bench.ledger))
    measure = dataclasses.replace(
        parts.measure, bakeoff=dataclasses.replace(bakeoff, bench=full)
    )
    found = asyncio.run(
        compare(dataclasses.replace(parts, measure=measure), comparing.pair(), Told())
    )
    assert isinstance(found, Refusal), found
    assert (found.reason, found.message.text) == ("service_fault", "Made-up full disk.")


def test_a_server_that_does_not_start_fails_the_comparison_with_its_reason(
    tmp_path: Path,
) -> None:
    comparing = Comparing(tmp_path)
    comparing.kit.start()
    comparing.start_fails = Failure(
        kind="unavailable", effect="none", message="Made-up start.", source="t"
    )
    found = comparing.compare()
    assert isinstance(found, Refusal), found
    assert (found.reason, found.message.text) == ("local_model_down", "Made-up start.")
    assert comparing.stages() == ["rule"]


# The rule and the capture set.


def kitchen_log(comparing: Comparing) -> None:
    kitchen = History("kitchen")
    answered_run(kitchen, "Kettle?", "run-1", MATCHED)
    answered_run(kitchen, "Milk?", "run-2", MATCHED)
    comparing.kit.log = asyncio.run(saved(kitchen))
    comparing.kit.chat_ids = frozenset({MATCHED})


def counts_milk_large(request: ModelRequest) -> int:
    texts = [
        p.text for m in request.messages for p in m.parts if isinstance(p, TextPart)
    ]
    return 60_000 if any("Milk" in text for text in texts) else 1_000


def test_with_no_rule_row_it_captures_and_writes_the_first(tmp_path: Path) -> None:
    comparing = Comparing(tmp_path)
    kitchen_log(comparing)
    found = result(comparing.compare())
    [rule] = [s for s in comparing.kit.steps() if s.stage == "rule"]
    assert rule.replaces == ""
    assert "needed a capture set" in rule.why
    assert rule.capture_counts["requests"] == 2
    assert found["model"] == TRIED


def test_a_rule_changed_in_the_checkout_gets_a_new_rule_row(tmp_path: Path) -> None:
    comparing = Comparing(tmp_path)
    comparing.kit.start()
    kitchen_log(comparing)
    path = comparing.kit.bench.root / "bench" / "bakeoff_rule.toml"
    path.write_text(path.read_text().replace("tie_points = 3", "tie_points = 4"))
    first = comparing.kit.steps()[0]
    result(comparing.compare())
    rules = [s for s in comparing.kit.steps() if s.stage == "rule"]
    assert len(rules) == 2
    assert rules[1].replaces == first.rule_hash
    assert "needed a capture set" in rules[1].why
    rule = read_bakeoff_rule(rules[1].rule)
    assert not isinstance(rule, Failure) and rule.tie_points == 4


def test_a_capture_set_whose_file_is_gone_is_built_again(tmp_path: Path) -> None:
    comparing = Comparing(tmp_path)
    comparing.kit.start()
    kitchen_log(comparing)
    for file in comparing.kit.captures().glob("capture-*"):
        file.unlink()
    result(comparing.compare())
    rules = [s for s in comparing.kit.steps() if s.stage == "rule"]
    assert len(rules) == 2
    assert rules[1].rule_hash == rules[0].rule_hash
    assert rules[1].capture_counts["requests"] == 2


def test_requests_too_large_for_the_tried_model_are_counted_again_with_both(
    tmp_path: Path,
) -> None:
    comparing = Comparing(tmp_path)
    kitchen_log(comparing)

    async def count(request: ModelRequest) -> int:
        comparing.tried_model.counted.append(request)
        return counts_milk_large(request)

    comparing.tried_model.count_tokens = count  # type: ignore[method-assign]
    found = result(comparing.compare())
    rules = [s for s in comparing.kit.steps() if s.stage == "rule"]
    assert len(rules) == 2
    assert f"too large for {TRIED}" in rules[1].why
    assert rules[1].capture_counts["requests"] == 1
    assert rules[1].capture_counts["too_large"] == 1
    in_use, tried = comparing.candidates()
    assert (in_use.capture_set_hash, tried.capture_set_hash) == (
        rules[1].capture_set_hash,
        rules[1].capture_set_hash,
    )
    assert found["model"] == TRIED
    assert len(comparing.started) == 1
