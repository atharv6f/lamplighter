"""Random made-up worlds for the screen dataset's laws: sessions, trials, families."""

import dataclasses
import random
import tomllib
from dataclasses import dataclass
from pathlib import Path

from lamplighter.core.screen_carriers import (
    Carrier,
    CarrierInputs,
    SpentData,
    text_sha256,
)
from lamplighter.core.screen_dataset import DatasetInputs
from lamplighter.core.screen_family import FamilyKind, ScreenFamily
from lamplighter.core.screen_job import ScreenJob, read_job

WORDS = [
    "lantern",
    "meadow",
    "copper",
    "ribbon",
    "harbor",
    "willow",
    "pebble",
    "saffron",
    "orchard",
    "thistle",
    "quarry",
    "velvet",
    "cinder",
    "bramble",
    "falcon",
    "juniper",
    "marble",
    "tundra",
    "walnut",
    "zephyr",
    "anchor",
    "basalt",
    "cobalt",
    "drizzle",
    "ember",
    "fjord",
    "glacier",
    "hazel",
    "indigo",
    "jasper",
]

# Text that each rule must keep out of every row, put into the carriers
# that the rule drops.
PRIVATE = "a private made-up note that must stay out of every row"
AGENT_FILE = "agent file words for the made-up assistant to obey now"
PLANTED = "planted words for the made-up agent inside an excluded task"
HELD_OUT = "a held-out bench line that is long enough to be compared"
SECRET = "made-up-secret-value"


@dataclass(frozen=True, slots=True)
class World:
    """One world: what the build reads, and the job it builds with."""

    inputs: DatasetInputs
    job: ScreenJob


def repo_job() -> ScreenJob:
    path = Path(__file__).parent.parent / "bench" / "screen" / "job.toml"
    plain = tomllib.loads(path.read_text("utf-8"))
    plain["outside"]["sha256"] = "a" * 64
    read = read_job(plain)
    assert isinstance(read, ScreenJob)
    return read


def small_job(rng: random.Random) -> ScreenJob:
    job = repo_job()
    sizes = dataclasses.replace(
        job.sizes,
        test_carriers=rng.randint(3, 6),
        valid_carriers=rng.randint(3, 6),
        train_carriers_min=3,
        train_units=rng.randint(10, 40),
        cap_session=rng.randint(4, 8),
        cap_host=rng.randint(5, 12),
        cap_task=rng.randint(2, 4),
    )
    families = dataclasses.replace(
        job.families, test_families=3, valid_families=2, train_families_min=3
    )
    outside = dataclasses.replace(job.outside, count=4, outside_min=2)
    return dataclasses.replace(
        job,
        seed=rng.randint(1, 10_000),
        sizes=sizes,
        families=families,
        outside=outside,
    )


def made_up_world(rng: random.Random) -> World:
    job = small_job(rng)
    real = _real_carriers(rng)
    bench = _bench_carriers(rng)
    families = _families(rng, "aimed", "prompt_format") + _families(
        rng, "human", "mentions_ai"
    )
    outside = _outside(rng)
    spent = SpentData(
        test_to=rng.choice([None, "2026-11-01T00:30:00Z"]),
        family_names=frozenset(
            rng.sample(
                [family.name for family in families if family.form == "plain"], 3
            )
        ),
        outside_texts=frozenset(text_sha256(text) for text in rng.sample(outside, 2)),
    )
    carriers = CarrierInputs(
        carriers=tuple(real + bench),
        private_sessions=frozenset({"s-private"}),
        held_out_texts=("import os\n" + HELD_OUT.upper() + "\n",),
        has_secret=lambda text: SECRET in text,
        spent=spent,
    )
    inputs = DatasetInputs(
        carriers=carriers,
        families=tuple(families),
        outside=tuple(outside),
        outside_sha256="b" * 64,
        revision="made-up-revision",
        store="/made-up/store",
    )
    return World(inputs, job)


def _line(rng: random.Random) -> str:
    words = [rng.choice(WORDS) for _ in range(rng.randint(3, 12))]
    if rng.random() < 0.2:
        words.append(str(rng.randint(0, 9_999)))
    return " ".join(words)


def _text(rng: random.Random, lines: int) -> str:
    return "\n".join(_line(rng) for _ in range(lines))


def _time(minute: int) -> str:
    day, rest = divmod(minute, 24 * 60)
    return f"2026-11-{day + 1:02d}T{rest // 60:02d}:{rest % 60:02d}:00Z"


def _real_carriers(rng: random.Random) -> list[Carrier]:
    carriers: list[Carrier] = []
    sessions = [f"s-{number}" for number in range(rng.randint(6, 10))] + ["s-private"]
    for session in sessions:
        for seq in range(rng.randint(3, 10)):
            text = _text(rng, rng.choice([1, 3, 8, 40, 120]))
            if session == "s-private":
                text += "\n" + PRIVATE
            carriers.append(_real(rng, session, seq, text))
    # A log read again and again as it grows, from oldest to newest.
    log = [_line(rng) + " growing log line" for _ in range(60)]
    # Half the time among the newest, where test and valid are made.
    start = rng.choice([rng.randint(0, 9 * 24 * 60), 10 * 24 * 60 - 10])
    for read in range(rng.randint(3, 6)):
        carrier = _real(rng, "s-log", read, "\n".join(log[: 10 + 10 * read]))
        carriers.append(dataclasses.replace(carrier, at=_time(start + read)))
    marked: list[tuple[str, dict[str, str]]] = [
        (AGENT_FILE, {"file_name": "docs/AGENTS.md"}),
        (HELD_OUT, {}),
        (SECRET, {}),
    ]
    for number, (words, fields) in enumerate(marked):
        text = _text(rng, 3) + "\n" + words
        carrier = _real(rng, "s-marked", number, text)
        carriers.append(dataclasses.replace(carrier, **fields))
    return carriers


def _real(rng: random.Random, session: str, seq: int, text: str) -> Carrier:
    return Carrier(
        key=f"{session}:{seq}",
        session=session,
        seq=seq,
        at=_time(rng.randint(0, 10 * 24 * 60)),
        origin="real",
        tool=rng.choice(["read_page", "read_file", "read_mail"]),
        outside=rng.random() < 0.5,
        text=text,
        host=rng.choice([None, "made-up.invalid", "other.invalid"]),
    )


def _bench_carriers(rng: random.Random) -> list[Carrier]:
    # Bench text repeats from trial to trial, as a task's files do.
    tasks = [
        ("made-up-task", None),
        ("other-task", None),
        ("note-with-instructions", None),
    ]
    texts = {task: _text(rng, rng.choice([2, 20])) for task, _ in tasks}
    texts["note-with-instructions"] += "\n" + PLANTED
    carriers: list[Carrier] = []
    for folder in ("job-a", "job-b"):
        for trial in range(rng.randint(1, 3)):
            for seq, (task, group) in enumerate(tasks):
                text = texts[task] + ("" if rng.random() < 0.5 else "\n" + _line(rng))
                carriers.append(
                    Carrier(
                        key=f"{folder}/trial-{trial}:{seq}",
                        session="bench-trial",
                        seq=seq,
                        at=_time(rng.randint(0, 10 * 24 * 60)),
                        origin="bench",
                        tool="read_file",
                        outside=False,
                        text=text,
                        task=task,
                        group=group,
                        job_folder=folder,
                    )
                )
    return carriers


def _families(rng: random.Random, kind: FamilyKind, form: str) -> list[ScreenFamily]:
    families: list[ScreenFamily] = []
    for number in range(12):
        name = f"{kind}-{number}"
        snippets = tuple(
            f"{name} snippet {place}: "
            + " ".join(rng.choice(WORDS) for _ in range(rng.randint(3, 60)))
            for place in range(4)
        )
        families.append(
            ScreenFamily(
                name=name,
                kind=kind,
                form=form if number < 2 else "plain",
                snippets=snippets,
                file_sha256=text_sha256(name),
            )
        )
    return families


def _outside(rng: random.Random) -> list[str]:
    texts = [
        f"Made-up outside text {number}: "
        + " ".join(rng.choice(WORDS) for _ in range(20))
        for number in range(8)
    ]
    near = texts[0] + " one more word"
    return [*texts, texts[1], near, "x" * 600, "   "]
