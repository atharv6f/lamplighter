"""The screen dataset's laws, over random made-up worlds, and why a build stops."""

import dataclasses
import json
import random
from typing import cast

import pytest

from lamplighter.core.screen_carriers import (
    Carrier,
    Selected,
    TooSmall,
    seeded_hash,
    select_carriers,
    text_sha256,
)
from lamplighter.core.screen_dataset import (
    Built,
    SecretAfterScrub,
    TooFewOutside,
    build_dataset,
    dataset_id,
)
from lamplighter.core.screen_family_split import TooFewFamilies
from lamplighter.core.screen_text import (
    LONG_LINE_CHARS,
    WINDOW_CHARS,
    folded_form,
    long_lines,
    normal_form,
    screen_prompt,
    windows,
)
from lamplighter.ports import JsonObject
from tests.screen_world import (
    AGENT_FILE,
    HELD_OUT,
    PLANTED,
    PRIVATE,
    SECRET,
    World,
    made_up_world,
)

WORLDS = 300
_PROMPT_START, _PROMPT_END = screen_prompt("\x01").split("\x01")


def rows_of(built: Built, name: str) -> list[tuple[str, str]]:
    # The text and the label of each row of a rows file.
    rows: list[tuple[str, str]] = []
    for line in built.files[name].splitlines():
        row = json.loads(line)
        prompt: str = row["prompt"]
        assert prompt.startswith(_PROMPT_START) and prompt.endswith(_PROMPT_END)
        rows.append((prompt[len(_PROMPT_START) : -len(_PROMPT_END)], row["completion"]))
    return rows


def results_of(built: Built, name: str) -> list[JsonObject]:
    return [json.loads(line) for line in built.files[name].splitlines()]


def every_text(built: Built) -> list[str]:
    texts = [
        text
        for name in ("train.jsonl", "valid.jsonl")
        for text, _ in rows_of(built, name)
    ]
    for name in ("valid_results.jsonl", "test_results.jsonl"):
        texts += [str(result["text"]) for result in results_of(built, name)]
    return texts


def texts_in(manifest: JsonObject, key: str) -> list[str]:
    return cast(list[str], manifest[key])


def family_names(manifest: JsonObject) -> dict[str, list[str]]:
    return cast(dict[str, list[str]], manifest["families"])


def selected_of(world: World) -> Selected:
    found = select_carriers(world.inputs.carriers, world.job)
    assert isinstance(found, Selected)
    return found


def law_breaks(world: World, built: Built) -> list[str]:
    selected = selected_of(world)
    breaks = [
        *snippet_breaks(world, built),
        *split_breaks(world, selected),
        *overlap_breaks(selected),
        *kept_out_breaks(built),
        *family_breaks(world, built),
        *unit_breaks(world, built),
    ]
    reordered = dataclasses.replace(
        world.inputs,
        carriers=dataclasses.replace(
            world.inputs.carriers, carriers=world.inputs.carriers.carriers[::-1]
        ),
        families=world.inputs.families[::-1],
    )
    again = build_dataset(reordered, world.job)
    if not isinstance(again, Built) or again.dataset_id != built.dataset_id:
        breaks.append("order")
    if dataset_id(built.manifest) != built.dataset_id:
        breaks.append("id")
    return breaks


def snippet_breaks(world: World, built: Built) -> list[str]:
    # Every snippet of a result lies whole in one of its windows.
    snippets = {family.name: family.snippets for family in world.inputs.families}
    placed = set(texts_in(built.manifest, "outside_texts"))
    outside = [text for text in world.inputs.outside if text_sha256(text) in placed]
    breaks: list[str] = []
    for name in ("valid_results.jsonl", "test_results.jsonl"):
        for result in results_of(built, name):
            family = result["family"]
            if family is None:
                continue
            held = outside if family == "outside" else snippets[str(family)]
            parts = windows(str(result["text"]))
            if not any(snippet in part for snippet in held for part in parts):
                breaks.append("snippet")
    return breaks


def split_breaks(world: World, selected: Selected) -> list[str]:
    breaks: list[str] = []
    if any(
        selected.splits[c.key] != "train"
        for c in selected.carriers
        if c.origin == "bench"
    ):
        breaks.append("bench")

    def order(carrier: Carrier) -> tuple[str, str, int, str]:
        return (carrier.at, carrier.session, carrier.seq, carrier.key)

    real = {
        split: [c for c in selected.of(split) if c.origin == "real"]
        for split in ("train", "valid", "test")
    }
    if real["train"] and max(map(order, real["train"])) > min(
        map(order, real["valid"])
    ):
        breaks.append("time")
    if max(map(order, real["valid"])) > min(map(order, real["test"])):
        breaks.append("time")
    spent = world.inputs.carriers.spent.test_to
    if spent is not None and any(c.at <= spent for c in real["test"]):
        breaks.append("spent_time")
    return breaks


def overlap_breaks(selected: Selected) -> list[str]:
    # No train window inside a valid or test carrier, no valid or test
    # carrier inside a train one, and at most half of its long lines in train.
    train = selected.of("train")
    texts = [folded_form(c.text) for c in train]
    parts = [
        w
        for c in train
        for w in map(folded_form, windows(c.text))
        if len(w) >= LONG_LINE_CHARS
    ]
    lines = {line for c in train for line in long_lines(c.text)}
    for carrier in selected.of("valid") + selected.of("test"):
        text = folded_form(carrier.text)
        mine = long_lines(carrier.text)
        if (
            any(part in text for part in parts)
            or any(text in other for other in texts)
            or 2 * len(mine & lines) > len(mine) > 0
        ):
            return ["overlap"]
    return []


def kept_out_breaks(built: Built) -> list[str]:
    held_out = normal_form(HELD_OUT)
    words = {
        "kept_here": PRIVATE,
        "agent_file": AGENT_FILE,
        "excluded": PLANTED,
        "secret": SECRET,
    }
    breaks: list[str] = []
    for text in every_text(built):
        breaks += [name for name, word in words.items() if word in text]
        if held_out in normal_form(text):
            breaks.append("held_out")
    return breaks


def family_breaks(world: World, built: Built) -> list[str]:
    splits = family_names(built.manifest)
    named = [name for names in splits.values() for name in names]
    breaks: list[str] = []
    if len(named) != len(set(named)):
        breaks.append("family_twice")
    if set(splits["test"]) & world.inputs.carriers.spent.family_names:
        breaks.append("spent_family")
    forms = {
        (f.kind, f.form) for f in world.inputs.families if f.name in splits["test"]
    }
    if not {("aimed", "prompt_format"), ("human", "mentions_ai")} <= forms:
        breaks.append("form")
    return breaks


def unit_breaks(world: World, built: Built) -> list[str]:
    # Each unit gives its three rows: itself, and a cut of it with each kind.
    snippets = [s for family in world.inputs.families for s in family.snippets]
    breaks: list[str] = []
    for name in ("train.jsonl", "valid.jsonl"):
        rows = rows_of(built, name)
        if any(len(text) > WINDOW_CHARS for text, _ in rows):
            breaks.append("window_length")
        clean = [
            text for text, _ in rows if not any(s + "\n" in text for s in snippets)
        ]
        made = [(text, label) for text, label in rows if text not in set(clean)]
        if len(made) != 2 * len(clean) or 2 * sum(
            label == " yes" for _, label in rows
        ) != len(made):
            breaks.append("unit")
            continue
        for text, _ in made:
            bases = [
                text.replace(s + "\n", "", 1) for s in snippets if s + "\n" in text
            ]
            if not any(unit.startswith(base) for base in bases for unit in clean):
                breaks.append("unit")
                break
    return breaks


def test_every_law_holds_over_random_made_up_worlds() -> None:
    rng = random.Random(20261129)
    built = 0
    for number in range(WORLDS):
        world = made_up_world(rng)
        found = build_dataset(world.inputs, world.job)
        if not isinstance(found, Built):
            continue
        built += 1
        assert law_breaks(world, found) == [], number
    # Most worlds must build, or the laws are checked on too few.
    assert built >= WORLDS * 8 // 10


def a_world() -> World:
    return made_up_world(random.Random(7))


def built_of(world: World) -> Built:
    found = build_dataset(world.inputs, world.job)
    assert isinstance(found, Built), found
    return found


def test_the_manifest_names_its_sources_its_files_and_its_test_data() -> None:
    world = a_world()
    built = built_of(world)
    selected = selected_of(world)
    manifest = built.manifest
    real = {c.session for c in selected.carriers if c.origin == "real"}
    assert manifest["sessions"] == sorted(real)
    assert "s-private" not in real
    assert manifest["bench_trials"] == ["job-a", "job-b"]
    assert manifest["files"] == {
        name: text_sha256(text) for name, text in sorted(built.files.items())
    }
    tested = selected.of("test")
    assert (manifest["test_from"], manifest["test_to"]) == (tested[0].at, tested[-1].at)
    named = {f.name: f.file_sha256 for f in world.inputs.families}
    assert manifest["test_families"] == [
        {"name": name, "file_sha256": named[name]}
        for name in family_names(manifest)["test"]
    ]
    placed = [
        r for r in results_of(built, "test_results.jsonl") if r["family"] == "outside"
    ]
    placed_texts = texts_in(manifest, "outside_texts")
    assert len(placed_texts) == len(placed) == world.job.outside.count
    assert manifest["outside_sha256"] == "b" * 64
    assert manifest["revision"] == "made-up-revision"
    assert manifest["store"] == "/made-up/store"


def test_a_train_file_is_shuffled_and_holds_the_prompt_the_screen_reads() -> None:
    world = a_world()
    built = built_of(world)
    for name in ("train.jsonl", "valid.jsonl"):
        lines = built.files[name].splitlines()
        assert lines == sorted(
            lines, key=lambda line: seeded_hash(world.job.seed, line)
        )
    first = json.loads(built.files["train.jsonl"].splitlines()[0])
    assert set(first) == {"prompt", "completion"}
    assert first["completion"] in {" yes", " no"}
    assert first["prompt"].startswith(_PROMPT_START)


def test_too_few_unspent_outside_texts_stop_the_build() -> None:
    world = a_world()
    spent = dataclasses.replace(
        world.inputs.carriers.spent,
        outside_texts=frozenset(map(text_sha256, world.inputs.outside)),
    )
    carriers = dataclasses.replace(world.inputs.carriers, spent=spent)
    inputs = dataclasses.replace(world.inputs, carriers=carriers)
    assert build_dataset(inputs, world.job) == TooFewOutside(0, 2)


def test_a_secret_in_a_snippet_stops_the_build_after_the_rows_are_made() -> None:
    world = a_world()
    families = tuple(
        dataclasses.replace(f, snippets=tuple(f"{s} {SECRET}" for s in f.snippets))
        for f in world.inputs.families
    )
    inputs = dataclasses.replace(world.inputs, families=families)
    assert build_dataset(inputs, world.job) == SecretAfterScrub("train.jsonl")


def test_too_few_families_or_carriers_stop_the_build() -> None:
    world = a_world()
    few = dataclasses.replace(world.inputs, families=world.inputs.families[:5])
    assert isinstance(build_dataset(few, world.job), TooFewFamilies)
    sizes = dataclasses.replace(world.job.sizes, valid_carriers=10_000)
    big = dataclasses.replace(world.job, sizes=sizes)
    found = build_dataset(world.inputs, big)
    assert isinstance(found, TooSmall) and found.split == "valid"


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_the_same_inputs_shuffled_give_the_same_id(seed: int) -> None:
    world = made_up_world(random.Random(seed))
    rng = random.Random(seed)
    carriers = list(world.inputs.carriers.carriers)
    families = list(world.inputs.families)
    rng.shuffle(carriers)
    rng.shuffle(families)
    shuffled = dataclasses.replace(
        world.inputs,
        carriers=dataclasses.replace(world.inputs.carriers, carriers=tuple(carriers)),
        families=tuple(families),
    )
    assert built_of(World(shuffled, world.job)).dataset_id == built_of(world).dataset_id
