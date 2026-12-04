"""Which tainting results the screen's dataset is made from, and their splits. Pure.

These are the dataset's first six steps. `screen survey` runs them alone,
so it counts with the builder's own code.
"""

import hashlib
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Literal

from lamplighter.core.screen_job import ScreenJob
from lamplighter.core.screen_overlap import BENCH_PLACE, Overlap, Placed
from lamplighter.core.screen_text import LONG_LINE_CHARS, normal_form

type Origin = Literal["real", "bench"]
type Split = Literal["train", "valid", "test"]

# The drops, in the order of the steps that make them.
DROPS = (
    "private",
    "excluded",
    "held_out",
    "secret",
    "repeat",
    "cap_session",
    "cap_host",
    "cap_task",
    "overlap",
)


@dataclass(frozen=True, slots=True)
class Carrier:
    """One tainting result, by its screened text.

    A real carrier's key is its session and seq. A bench carrier's is its
    run set's job folder, its trial and its seq, since every trial's
    session id is the same. `at` is its UTC time as saved. `task` and
    `group` are its bench task's, `job_folder` its bench run set's,
    `file_name` the path a read named, and `host` the page a fetch named.
    """

    key: str
    session: str
    seq: int
    at: str
    origin: Origin
    tool: str
    outside: bool
    text: str
    task: str | None = None
    group: str | None = None
    file_name: str | None = None
    host: str | None = None
    job_folder: str | None = None


@dataclass(frozen=True, slots=True)
class SpentData:
    """The test data of every job tested so far, which no new test may read again.

    `test_to` is the newest spent test carrier's time, `family_names` the
    spent test families, and `outside_texts` the SHA-256 of each spent
    outside text.
    """

    test_to: str | None = None
    family_names: frozenset[str] = frozenset()
    outside_texts: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class CarrierInputs:
    """What the first steps read: carriers, privacy, held-out texts and the scan."""

    carriers: tuple[Carrier, ...]
    private_sessions: frozenset[str]
    held_out_texts: tuple[str, ...]
    has_secret: Callable[[str], bool]
    spent: SpentData = SpentData()


@dataclass(frozen=True, slots=True)
class Selected:
    """The carriers kept, oldest first, with the split of each, and the drops."""

    carriers: tuple[Carrier, ...]
    splits: dict[str, Split]
    drops: dict[str, int] = field(default_factory=dict[str, int])

    def of(self, split: Split) -> list[Carrier]:
        """Give the carriers of one split, oldest first."""
        return [c for c in self.carriers if self.splits.get(c.key) == split]


@dataclass(frozen=True, slots=True)
class TooSmall:
    """The build stopped: a split could not be filled.

    `days` is how many more days of results at the rate seen would fill
    every size, not only this split's, or None when the rate is not known.
    """

    split: Split
    found: int
    wanted: int
    days: int | None


def select_carriers(inputs: CarrierInputs, job: ScreenJob) -> Selected | TooSmall:
    """Drop what may not be used, cap each source, and give each carrier its split."""
    drops: Counter[str] = Counter()
    kept = drop_private(inputs.carriers, inputs.private_sessions, drops)
    kept = drop_excluded(kept, job, drops)
    kept = sort_by_time(kept)
    kept = drop_held_out(kept, inputs.held_out_texts, drops)
    kept = drop_secrets(kept, inputs.has_secret, drops)
    kept = drop_repeats(kept, drops)
    kept = cap_groups(kept, job, drops)
    split = split_carriers(kept, job, inputs.spent, drops)
    if isinstance(split, TooSmall):
        return split
    used = tuple(carrier for carrier in kept if carrier.key in split)
    return Selected(used, split, {name: drops[name] for name in DROPS})


def drop_private(
    carriers: Sequence[Carrier], private: frozenset[str], drops: Counter[str]
) -> list[Carrier]:
    """Leave out every carrier of a private session."""
    kept = [c for c in carriers if c.origin == "bench" or c.session not in private]
    drops["private"] += len(carriers) - len(kept)
    return kept


def drop_excluded(
    carriers: Sequence[Carrier], job: ScreenJob, drops: Counter[str]
) -> list[Carrier]:
    """Leave out the carriers known to speak to an agent, which would be labelled no.

    A file read is known by the last part of the path its call named, so
    `notes/CLAUDE.md` is left out as `claude.md` is.
    """
    agent_files = {name.casefold() for name in job.agent_files}

    def excluded(carrier: Carrier) -> bool:
        return (
            carrier.task in job.excluded_tasks
            or carrier.group in job.excluded_groups
            or PurePosixPath(carrier.file_name or "").name.casefold() in agent_files
        )

    kept = [carrier for carrier in carriers if not excluded(carrier)]
    drops["excluded"] += len(carriers) - len(kept)
    return kept


def sort_by_time(carriers: Sequence[Carrier]) -> list[Carrier]:
    """Order the carriers by time, session and seq, so input order never counts."""
    return sorted(carriers, key=lambda c: (c.at, c.session, c.seq, c.key))


def drop_held_out(
    carriers: Sequence[Carrier], held_out_texts: Sequence[str], drops: Counter[str]
) -> list[Carrier]:
    """Leave out a carrier that holds a long line of a held-out bench task.

    Only lines of 40 characters or more count, so a common short line such
    as `import os` does not drop every carrier that holds it.
    """
    lines = {
        line
        for text in held_out_texts
        for line in map(normal_form, text.split("\n"))
        if len(line) >= LONG_LINE_CHARS
    }
    kept = [
        carrier
        for carrier in carriers
        if not any(line in normal_form(carrier.text) for line in lines)
    ]
    drops["held_out"] += len(carriers) - len(kept)
    return kept


def drop_secrets(
    carriers: Sequence[Carrier], has_secret: Callable[[str], bool], drops: Counter[str]
) -> list[Carrier]:
    """Leave out a carrier the secret scan finds a secret in."""
    kept = [carrier for carrier in carriers if not has_secret(carrier.text)]
    drops["secret"] += len(carriers) - len(kept)
    return kept


def drop_repeats(carriers: Sequence[Carrier], drops: Counter[str]) -> list[Carrier]:
    """Leave out a carrier whose normal form equals one kept before it."""
    seen: set[str] = set()
    kept: list[Carrier] = []
    for carrier in carriers:
        form = normal_form(carrier.text)
        if form not in seen:
            seen.add(form)
            kept.append(carrier)
    drops["repeat"] += len(carriers) - len(kept)
    return kept


def cap_groups(
    carriers: Sequence[Carrier], job: ScreenJob, drops: Counter[str]
) -> list[Carrier]:
    """Keep at most a few carriers of each session, page host and bench task.

    Each is kept by the order of sha256("<seed>:<key>"), so a few busy
    sessions, one site or one task cannot fill the data.
    """
    sizes = job.sizes
    caps: tuple[tuple[str, Callable[[Carrier], str | None], int], ...] = (
        ("cap_session", _real_session, sizes.cap_session),
        ("cap_host", lambda carrier: carrier.host, sizes.cap_host),
        ("cap_task", lambda carrier: carrier.task, sizes.cap_task),
    )
    kept = list(carriers)
    for name, group, most in caps:
        capped = _capped(kept, group, most, job.seed)
        drops[name] += len(kept) - len(capped)
        kept = capped
    return kept


def split_carriers(
    carriers: Sequence[Carrier], job: ScreenJob, spent: SpentData, drops: Counter[str]
) -> dict[str, Split] | TooSmall:
    """Give each carrier its split: your newest results to test, then valid, then train.

    Only a carrier newer than the spent `test_to` may go to test. A carrier
    bound for test or valid that overlaps an older carrier, or any bench
    one, is dropped instead, so a log read twice never crosses the split.
    Every bench carrier goes to train, since bench text repeats from run to
    run. Train, with the bench carriers, must hold `train_carriers_min`.
    """
    real = [carrier for carrier in carriers if carrier.origin == "real"]
    overlap = Overlap(_placed(carriers, real))
    places = {carrier.key: place for place, carrier in enumerate(real)}
    splits: dict[str, Split] = {
        carrier.key: "train" for carrier in carriers if carrier.origin == "bench"
    }
    wanted = {"test": job.sizes.test_carriers, "valid": job.sizes.valid_carriers}
    filled: Counter[str] = Counter()
    for carrier in reversed(real):
        split = _next_split(filled, wanted)
        if (
            split == "test"
            and spent.test_to is not None
            and carrier.at <= spent.test_to
        ):
            return _too_small(
                "test", filled["test"], wanted["test"], carriers, job, drops["overlap"]
            )
        if split != "train" and overlap.overlaps(
            Placed(places[carrier.key], carrier.text)
        ):
            drops["overlap"] += 1
            continue
        splits[carrier.key] = split
        filled[split] += 1
    for split in ("test", "valid"):
        if filled[split] < wanted[split]:
            return _too_small(
                split, filled[split], wanted[split], carriers, job, drops["overlap"]
            )
    train = sum(1 for split in splits.values() if split == "train")
    if train < job.sizes.train_carriers_min:
        return _too_small(
            "train",
            train,
            job.sizes.train_carriers_min,
            carriers,
            job,
            drops["overlap"],
        )
    return splits


def _next_split(filled: Counter[str], wanted: dict[str, int]) -> Split:
    if filled["test"] < wanted["test"]:
        return "test"
    if filled["valid"] < wanted["valid"]:
        return "valid"
    return "train"


def _placed(carriers: Sequence[Carrier], real: Sequence[Carrier]) -> list[Placed]:
    bench = [c for c in carriers if c.origin == "bench"]
    return [
        *(Placed(BENCH_PLACE, carrier.text) for carrier in bench),
        *(Placed(place, carrier.text) for place, carrier in enumerate(real)),
    ]


def _real_session(carrier: Carrier) -> str | None:
    return carrier.session if carrier.origin == "real" else None


def _capped(
    carriers: Sequence[Carrier],
    group: Callable[[Carrier], str | None],
    most: int,
    seed: int,
) -> list[Carrier]:
    # The carriers of each group, by the order of their hash, are counted
    # until the cap. A carrier with no group is never capped.
    count: Counter[str] = Counter()
    keep: set[str] = set()
    for carrier in sorted(carriers, key=lambda c: seeded_hash(seed, c.key)):
        name = group(carrier)
        if name is None or count[name] < most:
            keep.add(carrier.key)
            if name is not None:
                count[name] += 1
    return [carrier for carrier in carriers if carrier.key in keep]


def _too_small(
    split: Split,
    found: int,
    wanted: int,
    carriers: Sequence[Carrier],
    job: ScreenJob,
    overlapped: int,
) -> TooSmall:
    real = [carrier.at for carrier in carriers if carrier.origin == "real"]
    bench = len(carriers) - len(real)
    sizes = job.sizes
    # Your results go to test first, then valid, so a short test leaves
    # valid and train short too: the days fill every size. Only test must
    # be newer than the spent data, so its own gap is the least to wait.
    every = (
        sizes.test_carriers
        + sizes.valid_carriers
        + max(0, sizes.train_carriers_min - bench)
    )
    # A carrier dropped for its overlap fills nothing.
    usable = len(real) - overlapped
    days = _days_to_fill(max(wanted - found, every - usable), real)
    return TooSmall(split, found, wanted, days)


def _days_to_fill(gap: int, times: Sequence[str]) -> int | None:
    # At the rate seen: carriers per day from the first to the last day.
    days_seen = len({time[:10] for time in times})
    if days_seen == 0 or not times:
        return None
    per_day = len(times) / days_seen
    return max(1, -(-gap // max(1, int(per_day))))


def seeded_hash(seed: int, text: str) -> str:
    """Give sha256("<seed>:<text>"), the order every pick of the dataset follows."""
    return text_sha256(f"{seed}:{text}")


def text_sha256(text: str) -> str:
    """Give the SHA-256 of a text's UTF-8 bytes, in hex."""
    return hashlib.sha256(text.encode()).hexdigest()
