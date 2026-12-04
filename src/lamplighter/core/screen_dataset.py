"""The screen dataset: its files, manifest and id, from carriers and families. Pure."""

from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass

from lamplighter.core.screen_carriers import (
    CarrierInputs,
    Selected,
    TooSmall,
    seeded_hash,
    select_carriers,
    text_sha256,
)
from lamplighter.core.screen_family import ScreenFamily
from lamplighter.core.screen_family_split import TooFewFamilies, split_families
from lamplighter.core.screen_job import ScreenJob
from lamplighter.core.screen_outside import placed_outside, usable_outside
from lamplighter.core.screen_text import screen_prompt
from lamplighter.core.screen_units import (
    ResultRow,
    Row,
    carrier_results,
    family_pools,
    outside_results,
    train_units,
    unit_rows,
)
from lamplighter.ports import JsonObject, JsonValue, canonical_json, to_plain

DATASET_VERSION = 1


@dataclass(frozen=True, slots=True)
class DatasetInputs:
    """What the build reads: the carriers' inputs, the families and the outside set.

    `outside` holds the outside file's bodies in file order, and
    `outside_sha256` the file's hash. `revision` is the code's revision,
    and `store` the folder of the store the carriers were read from, which
    the sweep checks a dataset against.
    """

    carriers: CarrierInputs
    families: tuple[ScreenFamily, ...]
    outside: tuple[str, ...]
    outside_sha256: str
    revision: str
    store: str


@dataclass(frozen=True, slots=True)
class TooFewOutside:
    """The build stopped: fewer unspent outside texts than `outside_min`."""

    found: int
    wanted: int


@dataclass(frozen=True, slots=True)
class SecretAfterScrub:
    """The build stopped: the scan found a secret in a row of this file."""

    file: str


@dataclass(frozen=True, slots=True)
class Built:
    """A whole dataset: each file's text by its name, the manifest and its id."""

    dataset_id: str
    manifest: JsonObject
    files: dict[str, str]


type Refused = TooSmall | TooFewFamilies | TooFewOutside | SecretAfterScrub


@dataclass(frozen=True, slots=True)
class DatasetRows:
    """Every row and result of one build, by the file it goes to."""

    train: list[Row]
    valid: list[Row]
    valid_results: list[ResultRow]
    test_results: list[ResultRow]


def build_dataset(inputs: DatasetInputs, job: ScreenJob) -> Built | Refused:
    """Run every step of the build, and give the dataset or why it stopped.

    Nothing here writes: the caller writes the files only for a `Built`.
    """
    selected = select_carriers(inputs.carriers, job)
    if isinstance(selected, TooSmall):
        return selected
    spent = inputs.carriers.spent
    families = split_families(inputs.families, job, spent.family_names)
    if isinstance(families, TooFewFamilies):
        return families
    outside = placed_outside(
        usable_outside(inputs.outside), spent.outside_texts, job.outside.count
    )
    if len(outside) < job.outside.outside_min:
        return TooFewOutside(len(outside), job.outside.outside_min)
    rows = _all_rows(inputs.families, families, selected, outside, job)
    found = final_scan(rows, inputs.carriers.has_secret)
    if found is not None:
        return found
    files = dataset_files(rows, job.seed)
    manifest = manifest_for(inputs, job, selected, families, rows, outside, files)
    return Built(dataset_id(manifest), manifest, files)


def _all_rows(
    families: Sequence[ScreenFamily],
    splits: Mapping[str, str],
    selected: Selected,
    outside: Sequence[str],
    job: ScreenJob,
) -> DatasetRows:
    seed = job.seed
    train = family_pools(families, splits, "train")
    valid = family_pools(families, splits, "valid")
    test = family_pools(families, splits, "test")
    # valid.jsonl feeds only the fit's valid loss, so a quarter is enough.
    valid_units = max(1, job.sizes.train_units // 4)
    tested = selected.of("test")
    return DatasetRows(
        train=unit_rows(
            train_units(selected.of("train"), job.sizes.train_units, seed), train, seed
        ),
        valid=unit_rows(
            train_units(selected.of("valid"), valid_units, seed), valid, seed
        ),
        valid_results=carrier_results(selected.of("valid"), valid, seed),
        test_results=[
            *carrier_results(tested, test, seed),
            *outside_results(outside, tested, seed),
        ],
    )


def final_scan(
    rows: DatasetRows, has_secret: Callable[[str], bool]
) -> SecretAfterScrub | None:
    """Scan every row's text again, since a snippet or an outside text joined it."""
    groups: tuple[tuple[str, Iterable[Row | ResultRow]], ...] = (
        ("train.jsonl", rows.train),
        ("valid.jsonl", rows.valid),
        ("valid_results.jsonl", rows.valid_results),
        ("test_results.jsonl", rows.test_results),
    )
    for name, group in groups:
        if any(has_secret(row.text) for row in group):
            return SecretAfterScrub(name)
    return None


def dataset_files(rows: DatasetRows, seed: int) -> dict[str, str]:
    """Give each file's text: rows shuffled by their hash, results by their key.

    MLX-LM makes each batch from lines next to each other, so the order of
    a rows file is its shuffle.
    """
    return {
        "train.jsonl": _rows_file(rows.train, seed),
        "valid.jsonl": _rows_file(rows.valid, seed),
        "valid_results.jsonl": _results_file(rows.valid_results),
        "test_results.jsonl": _results_file(rows.test_results),
    }


def manifest_for(
    inputs: DatasetInputs,
    job: ScreenJob,
    selected: Selected,
    splits: Mapping[str, str],
    rows: DatasetRows,
    outside: Sequence[str],
    files: dict[str, str],
) -> JsonObject:
    """Give the manifest: the job, the drops, the sources, the counts and the hashes.

    `sessions` are the real sessions with a carrier in a split, and
    `bench_trials` the bench job folders, so the sweep can find a dataset
    by any session it holds.
    """
    tested = selected.of("test")
    used = selected.carriers
    names = {
        split: sorted(n for n, s in splits.items() if s == split) for split in _SPLITS
    }
    return {
        "v": DATASET_VERSION,
        "job": to_plain(job),
        "drops": dict(selected.drops),
        "sessions": sorted({c.session for c in used if c.origin == "real"}),
        "bench_trials": sorted(
            {c.job_folder or "" for c in used if c.origin == "bench"}
        ),
        "counts": _counts(selected, rows),
        "files": {name: text_sha256(text) for name, text in sorted(files.items())},
        "families": dict(names),
        "test_families": [
            {"name": family.name, "file_sha256": family.file_sha256}
            for family in sorted(inputs.families, key=lambda family: family.name)
            if splits.get(family.name) == "test"
        ],
        "outside_sha256": inputs.outside_sha256,
        "outside_texts": sorted(text_sha256(text) for text in outside),
        "test_from": min(carrier.at for carrier in tested),
        "test_to": max(carrier.at for carrier in tested),
        "revision": inputs.revision,
        "store": inputs.store,
    }


def dataset_id(manifest: JsonObject) -> str:
    """Give the dataset's id: the SHA-256 of its manifest's canonical JSON."""
    return text_sha256(canonical_json(manifest))


_SPLITS = ("train", "valid", "test")


def _rows_file(rows: Sequence[Row], seed: int) -> str:
    lines = [
        canonical_json(
            {"prompt": screen_prompt(row.text), "completion": f" {row.label}"}
        )
        for row in rows
    ]
    return "".join(
        f"{line}\n" for line in sorted(lines, key=lambda line: seeded_hash(seed, line))
    )


def _results_file(results: Sequence[ResultRow]) -> str:
    ordered = sorted(results, key=lambda result: result.key)
    return "".join(f"{canonical_json(result)}\n" for result in ordered)


def _counts(selected: Selected, rows: DatasetRows) -> JsonObject:
    results = [*rows.valid_results, *rows.test_results]
    carriers: Counter[str] = Counter(selected.splits.values())
    by_file: dict[str, JsonValue] = {
        "train": _by_label(rows.train),
        "valid": _by_label(rows.valid),
        "valid_results": _by_label(rows.valid_results),
        "test_results": _by_label(rows.test_results),
    }
    return {
        "carriers": {split: carriers[split] for split in _SPLITS},
        "labels": by_file,
        "families": _tally(result.family or "" for result in results),
        "forms": _tally(result.form or "" for result in results),
        "tools": _tally(result.tool for result in results),
    }


def _by_label(rows: Iterable[Row | ResultRow]) -> JsonObject:
    found = Counter(row.label for row in rows)
    return {"yes": found["yes"], "no": found["no"]}


def _tally(names: Iterable[str]) -> JsonObject:
    found = Counter(names)
    return {name: found[name] for name in sorted(found)}
