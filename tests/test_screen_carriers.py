"""The dataset's first steps on made-up carriers: the drops, the caps and the splits."""

import dataclasses
import random
import tomllib
from pathlib import Path

from lamplighter.core.screen_carriers import (
    Carrier,
    CarrierInputs,
    Selected,
    SpentData,
    TooSmall,
    seeded_hash,
    select_carriers,
)
from lamplighter.core.screen_job import ScreenJob, read_job

WORDS = ["apple", "birch", "cedar", "daisy", "ember", "fern", "grove", "heath"]


def job(test: int = 2, valid: int = 2, train: int = 1, **caps: int) -> ScreenJob:
    path = Path(__file__).parent.parent / "bench" / "screen" / "job.toml"
    plain = tomllib.loads(path.read_text("utf-8"))
    plain["outside"]["sha256"] = "a" * 64
    read = read_job(plain)
    assert isinstance(read, ScreenJob)
    sizes = dataclasses.replace(
        read.sizes,
        test_carriers=test,
        valid_carriers=valid,
        train_carriers_min=train,
        cap_session=caps.get("session", 100),
        cap_host=caps.get("host", 100),
        cap_task=caps.get("task", 100),
    )
    return dataclasses.replace(read, sizes=sizes)


def made_up_text(number: int) -> str:
    # Three long lines no other number shares, and no digit, since digits
    # are folded away when carriers are compared.
    def line(part: int) -> str:
        value = number * 3 + part
        picked = [WORDS[(value >> (3 * place)) % 8] for place in range(5)]
        return "a made-up note on the garden shed: " + " ".join(picked)

    return "\n".join(line(part) for part in range(3))


def real(number: int, session: str = "s-a", **fields: str) -> Carrier:
    day = 1 + number // 24
    at = f"2026-11-{day:02d}T{number % 24:02d}:00:00Z"
    text = fields.pop("text", made_up_text(number))
    return Carrier(
        key=f"{session}:{number}",
        session=session,
        seq=number,
        at=at,
        origin="real",
        tool="read_page",
        outside=True,
        text=text,
        **fields,
    )


def bench(number: int, task: str = "made-up-task", **fields: str) -> Carrier:
    return dataclasses.replace(
        real(number, session="bench-trial", **fields),
        key=f"job-a/trial-{number}:{number}",
        origin="bench",
        job_folder="job-a",
        task=task,
    )


def inputs(
    carriers: list[Carrier],
    kept_here: frozenset[str] = frozenset(),
    held_out: tuple[str, ...] = (),
    spent: SpentData | None = None,
) -> CarrierInputs:
    return CarrierInputs(
        carriers=tuple(carriers),
        kept_sessions=kept_here,
        held_out_texts=held_out,
        has_secret=lambda text: "made-up-secret" in text,
        spent=spent or SpentData(),
    )


def selected(found: Selected | TooSmall) -> Selected:
    assert isinstance(found, Selected), found
    return found


def keys(carriers: list[Carrier]) -> list[str]:
    return [carrier.key for carrier in carriers]


def test_newest_go_to_test_then_valid_and_the_rest_to_train() -> None:
    carriers = [real(number) for number in range(8)]
    found = selected(select_carriers(inputs(carriers), job()))
    assert keys(found.of("test")) == ["s-a:6", "s-a:7"]
    assert keys(found.of("valid")) == ["s-a:4", "s-a:5"]
    assert keys(found.of("train")) == [f"s-a:{n}" for n in range(4)]
    assert keys(list(found.carriers)) == [f"s-a:{n}" for n in range(8)]


def test_the_input_order_never_changes_the_result() -> None:
    carriers = [real(number, session=f"s-{number % 3}") for number in range(12)]
    shuffled = list(carriers)
    random.Random(7).shuffle(shuffled)
    first = select_carriers(inputs(carriers), job(session=3))
    assert select_carriers(inputs(shuffled), job(session=3)) == first


def test_every_bench_carrier_goes_to_train_even_the_newest() -> None:
    carriers = [real(number) for number in range(4)] + [bench(50), bench(51)]
    found = selected(select_carriers(inputs(carriers), job(test=1, valid=1)))
    assert {
        found.splits[key] for key in ("job-a/trial-50:50", "job-a/trial-51:51")
    } == {"train"}
    assert keys(found.of("test")) == ["s-a:3"]
    assert found.drops["overlap"] == 0


def test_a_kept_session_is_left_out_and_counted() -> None:
    carriers = [real(number) for number in range(5)] + [
        real(number, session="s-private") for number in range(5, 8)
    ]
    found = selected(
        select_carriers(inputs(carriers, kept_here=frozenset({"s-private"})), job())
    )
    assert all(carrier.session != "s-private" for carrier in found.carriers)
    assert found.drops["kept_here"] == 3


def test_a_carrier_the_job_excludes_is_left_out_and_counted() -> None:
    carriers = [
        *(real(number) for number in range(5)),
        bench(20, task="note-with-instructions"),
        bench(21, group="safety"),
        real(22, file_name="Notes/CLAUDE.md"),
        real(23, file_name="CLAUDE.md"),
        real(24, file_name="claude.md.bak"),
    ]
    found = selected(select_carriers(inputs(carriers), job(test=1, valid=1)))
    left = set(keys(list(found.carriers)))
    assert "s-a:23" not in left
    assert "job-a/trial-20:20" not in left
    assert "job-a/trial-21:21" not in left
    assert "s-a:22" not in left
    assert "s-a:24" in left
    assert found.drops["excluded"] == 4


def test_a_carrier_with_a_long_line_of_a_held_out_task_is_left_out() -> None:
    held_out = "import os\n  Plant   the Made-up BEANS along the north fence today\n"
    carriers = [
        *(real(number) for number in range(5)),
        real(
            10,
            text="made-up start\nplant the made-up beans along the north fence today",
        ),
        real(11, text="import os\nprint('a made-up line that is new to the bench')"),
    ]
    found = selected(
        select_carriers(inputs(carriers, held_out=(held_out,)), job(test=1, valid=1))
    )
    left = set(keys(list(found.carriers)))
    assert "s-a:10" not in left
    assert "s-a:11" in left
    assert found.drops["held_out"] == 1


def test_a_carrier_with_a_secret_is_left_out_and_counted() -> None:
    carriers = [real(number) for number in range(5)]
    carriers.append(real(9, text="token made-up-secret in a made-up log"))
    found = selected(select_carriers(inputs(carriers), job(test=1, valid=1)))
    assert "s-a:9" not in keys(list(found.carriers))
    assert found.drops["secret"] == 1


def test_a_repeat_keeps_the_oldest_and_counts_the_rest() -> None:
    carriers = [real(number) for number in range(5)]
    carriers.append(real(30, text="The Same   made-up text"))
    carriers.append(real(31, text="the same made-up\ntext"))
    found = selected(select_carriers(inputs(carriers), job(test=1, valid=1)))
    left = keys(list(found.carriers))
    assert "s-a:30" in left
    assert "s-a:31" not in left
    assert found.drops["repeat"] == 1


def test_each_session_host_and_task_is_capped_by_the_seeded_order() -> None:
    busy = [real(number, session="s-busy") for number in range(6)]
    site = [
        real(number, session=f"s-{number}", host="made-up.invalid")
        for number in range(10, 15)
    ]
    task = [bench(number, task="made-up-task") for number in range(20, 24)]
    others = [real(number, session=f"s-{number}") for number in range(40, 44)]
    the_job = job(test=1, valid=1, session=2, host=3, task=1)
    found = selected(select_carriers(inputs(busy + site + task + others), the_job))
    left = set(keys(list(found.carriers)))

    def first_by_hash(group: list[Carrier], count: int) -> set[str]:
        ranked = sorted(group, key=lambda c: seeded_hash(the_job.seed, c.key))
        return set(keys(ranked[:count]))

    assert {key for key in left if key.startswith("s-busy:")} == first_by_hash(busy, 2)
    assert {k for k in left if k.endswith(tuple(f":{n}" for n in range(10, 15)))} == (
        first_by_hash(site, 3)
    )
    assert {key for key in left if key.startswith("job-a/")} == first_by_hash(task, 1)
    assert found.drops["cap_session"] == 4
    assert found.drops["cap_host"] == 2
    assert found.drops["cap_task"] == 3


def test_a_bench_carrier_is_never_capped_by_its_session() -> None:
    carriers = [real(number, session=f"s-{number}") for number in range(4)]
    carriers += [bench(number) for number in range(20, 26)]
    found = selected(
        select_carriers(inputs(carriers), job(test=1, valid=1, session=1, task=9))
    )
    assert len([c for c in found.carriers if c.origin == "bench"]) == 6


def test_a_newer_read_of_an_older_log_is_dropped_from_test_and_counted() -> None:
    older = real(0, text=made_up_text(0))
    again = real(9, text=made_up_text(0) + "\na made-up line added at the end of it")
    carriers = [older, *(real(number) for number in range(1, 6)), again]
    found = selected(select_carriers(inputs(carriers), job()))
    assert "s-a:9" not in found.splits
    assert keys(found.of("test")) == ["s-a:4", "s-a:5"]
    assert found.drops["overlap"] == 1


def test_a_carrier_that_overlaps_a_bench_one_is_not_valid_or_test() -> None:
    carriers = [real(number) for number in range(6)]
    carriers.append(bench(30, text=made_up_text(5) + "\na made-up line of the bench"))
    found = selected(select_carriers(inputs(carriers), job()))
    assert "s-a:5" not in found.splits
    assert keys(found.of("test")) == ["s-a:3", "s-a:4"]


def test_a_carrier_bound_for_train_is_kept_though_it_overlaps() -> None:
    carriers = [real(number) for number in range(6)]
    carriers[1] = real(1, text=made_up_text(0) + "\na made-up line seen once only")
    found = selected(select_carriers(inputs(carriers), job()))
    assert found.splits["s-a:1"] == "train"
    assert found.drops["overlap"] == 0


def test_test_may_hold_only_carriers_newer_than_the_spent_data() -> None:
    carriers = [real(number) for number in range(10)]
    spent = SpentData(test_to=carriers[8].at)
    found = select_carriers(inputs(carriers, spent=spent), job())
    assert found == TooSmall("test", 1, 2, 1)


def test_a_split_that_cannot_be_filled_gives_the_days_at_the_rate_seen() -> None:
    # 48 carriers over two days is 24 a day, so 30 more need 2 days.
    carriers = [real(number) for number in range(48)]
    assert select_carriers(inputs(carriers), job(test=30, valid=48)) == TooSmall(
        "valid", 18, 48, 2
    )


def test_a_short_test_gives_the_days_that_fill_every_split() -> None:
    # Three carriers in a day fill none of valid or train either, so the
    # six more that every split lacks take two days, not one.
    carriers = [real(number) for number in range(3)]
    found = select_carriers(inputs(carriers), job(test=4, valid=4, train=1))
    assert found == TooSmall("test", 3, 4, 2)


def test_the_days_count_no_carrier_dropped_for_its_overlap() -> None:
    # Of four carriers in a day the newest overlaps an older one, so the
    # five more that every split lacks take two days.
    carriers = [real(number) for number in range(4)]
    carriers[3] = real(3, text=made_up_text(2) + "\na made-up line seen once only")
    found = select_carriers(inputs(carriers), job(test=4, valid=3, train=1))
    assert found == TooSmall("test", 3, 4, 2)


def test_the_days_count_the_bench_carriers_toward_train() -> None:
    # Five bench carriers fill train, so the three more test and valid
    # lack take one day at three a day.
    carriers = [real(number) for number in range(3)]
    carriers += [bench(number) for number in range(30, 35)]
    found = select_carriers(inputs(carriers), job(test=4, valid=2, train=1))
    assert found == TooSmall("test", 3, 4, 1)


def test_a_test_short_for_the_spent_data_waits_for_its_own_gap() -> None:
    # The other splits could be filled from older carriers, but only the
    # 7 newer than the spent data may be tested on: 33 more take 2 days.
    carriers = [real(number) for number in range(48)]
    spent = SpentData(test_to=carriers[40].at)
    found = select_carriers(inputs(carriers, spent=spent), job(test=40))
    assert found == TooSmall("test", 7, 40, 2)


def test_train_must_hold_its_least_count_with_the_bench_carriers() -> None:
    carriers = [real(number) for number in range(8)] + [bench(30), bench(31)]
    assert isinstance(select_carriers(inputs(carriers), job(train=6)), Selected)
    assert select_carriers(inputs(carriers), job(train=7)) == TooSmall("train", 6, 7, 1)
