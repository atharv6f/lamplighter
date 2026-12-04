"""The fault plan: drawn from the seed, every kind in range, and read back whole."""

import json
from collections import Counter

import pytest

from tests.faults.plan import (
    KINDS,
    LONG_OUTAGE_S,
    READ_TOOLS,
    STORES,
    Fault,
    FaultPlan,
    draw_plan,
    plan_json,
    read_plan,
)
from tests.sim.stretch import DAY_S, Stretch, draw_stretch

SEEDS = range(400)
# Made-up names of the writes of a calm run, in order.
POINTS = tuple(
    name
    for _ in range(10)
    for name in (
        "inbox.accept",
        "log.append:run_started",
        "outbox.enqueue",
        "effects.begin",
    )
)


def _plans() -> list[tuple[Stretch, FaultPlan]]:
    pairs: list[tuple[Stretch, FaultPlan]] = []
    for seed in SEEDS:
        stretch = draw_stretch(seed)
        pairs.append((stretch, draw_plan(seed, stretch, POINTS)))
    return pairs


PLANS = _plans()


def _of(kind: str) -> list[tuple[Stretch, Fault]]:
    return [(s, f) for s, plan in PLANS for f in plan.faults if f.kind == kind]


def test_a_seed_always_draws_the_same_plan() -> None:
    stretch = draw_stretch(4817)
    assert draw_plan(4817, stretch, POINTS) == draw_plan(4817, stretch, POINTS)
    assert draw_plan(4817, stretch, POINTS) != draw_plan(4818, stretch, POINTS)


def test_the_kinds_on_depend_on_the_seed_alone() -> None:
    # Swarm testing: the seed turns kinds on before anything of the stretch
    # is read, so a stretch with other calls keeps the same kinds on.
    for seed in range(50):
        one = {f.kind for f in draw_plan(seed, draw_stretch(seed), POINTS).faults}
        other = {f.kind for f in draw_plan(seed, draw_stretch(seed + 1), POINTS).faults}
        # A kind with nothing to hit in a stretch draws no fault there.
        assert one - {"lie", "twice", "check"} == other - {"lie", "twice", "check"}


def test_each_kind_is_on_for_about_half_the_seeds() -> None:
    on = Counter(kind for _, plan in PLANS for kind in {f.kind for f in plan.faults})
    for kind in KINDS:
        if kind in ("lie", "twice", "check"):
            continue
        assert 0.4 < on[kind] / len(PLANS) < 0.6, kind
    sizes = {len({f.kind for f in plan.faults}) for _, plan in PLANS}
    # Some seeds turn on only a kind or two, and some nearly all of them.
    assert min(sizes) <= 2 and max(sizes) >= 10


def test_each_kind_has_from_one_to_its_most() -> None:
    counts: dict[str, set[int]] = {kind: set() for kind in KINDS}
    for _, plan in PLANS:
        for kind, count in Counter(f.kind for f in plan.faults).items():
            counts[kind].add(count)
    assert counts["kill"] == set(range(1, 7))
    assert counts["long_outage"] == {1}
    for kind in KINDS:
        if kind in ("kill", "long_outage", "lie", "twice"):
            continue
        assert counts[kind] == {1, 2, 3}, kind


def test_the_faults_are_in_order() -> None:
    for _, plan in PLANS:
        ats = [f.at for f in plan.faults]
        assert ats == sorted(ats)


def test_a_kill_names_the_write_it_dies_at() -> None:
    sides: set[str | None] = set()
    for _, fault in _of("kill"):
        number = int(fault.at)
        assert fault.at == number and 1 <= number <= len(POINTS)
        assert fault.target == POINTS[number - 1]
        assert fault.size is not None and 10 <= fault.size <= 2 * 3600
        sides.add(fault.side)
    assert sides == {"before", "after"}


def test_a_run_with_no_writes_draws_no_kill() -> None:
    for seed in range(50):
        plan = draw_plan(seed, draw_stretch(seed), ())
        assert all(f.kind != "kill" for f in plan.faults)


def test_the_timed_faults_fall_in_the_stretch_with_their_sizes() -> None:
    sizes: dict[str, tuple[float, float] | None] = {
        "stop": None,
        "failure": (1.0, 120.0),
        "sleep": (60.0, 10 * 3600.0),
        "step": (-120.0, 120.0),
        "offline": (10.0, 3 * 3600.0),
        "model_down": (60.0, 3 * 3600.0),
    }
    for kind, size_range in sizes.items():
        for stretch, fault in _of(kind):
            assert 0 <= fault.at <= stretch.days * DAY_S, kind
            if size_range is None:
                assert fault.size is None
            else:
                low, high = size_range
                assert fault.size is not None and low <= fault.size <= high, kind
    assert {f.target for _, f in _of("failure")} == set(STORES)
    assert {f.target for _, f in _of("offline")} == {"refused", "silent"}
    assert any(f.size < 0 for _, f in _of("step") if f.size is not None)
    assert all(f.size == LONG_OUTAGE_S for _, f in _of("long_outage"))


def test_a_lie_hits_a_call_that_changes_something() -> None:
    for stretch, fault in _of("lie"):
        calls = {c.call_id: c for t in stretch.turns for step in t.steps for c in step}
        assert calls[str(fault.target)].tool not in READ_TOOLS


def test_twice_names_a_tagged_message_on_telegram() -> None:
    for stretch, fault in _of("twice"):
        sent = [m for m in stretch.messages if m.text == fault.target]
        assert len(sent) == 1
        assert sent[0].place == "telegram"
        assert sent[0].kind in ("say", "answer_older")
        assert fault.at == sent[0].at_s


def test_a_break_names_one_reply_of_a_turn() -> None:
    last_steps = 0
    for stretch, fault in _of("break"):
        tag, _, step = str(fault.target).partition("#")
        turn = next(t for t in stretch.turns if t.tag == tag)
        assert 0 <= int(step) <= len(turn.steps)
        # The text reply after calls, not only a turn that has no calls.
        last_steps += 0 < int(step) == len(turn.steps)
        assert fault.size is not None and 0 <= fault.size < 1
    assert last_steps > 0


def test_telegram_answers_with_one_of_its_errors() -> None:
    codes = Counter(f.target for _, f in _of("telegram"))
    assert set(codes) == {"429", "409", "500"}
    for _, fault in _of("telegram"):
        if fault.target == "429":
            assert fault.size is not None and 1 <= fault.size <= 30
        else:
            assert fault.size is None


def test_a_check_fault_names_a_job_and_an_attempt() -> None:
    hows: set[str] = set()
    for stretch, fault in _of("check"):
        job, _, how = str(fault.target).partition("/")
        assert job in {j.job_id for j in stretch.jobs if j.check is not None}
        hows.add(how)
        # 0 is the job's own run, then each repair.
        assert fault.size in (0.0, 1.0, 2.0)
    assert hows == {"crash", "timeout"}


def test_a_plan_reads_back_as_it_was_written() -> None:
    for _, plan in PLANS:
        assert read_plan(plan_json(plan)) == plan


def _saved(field: str, value: object) -> str:
    """Give a saved plan's text with one field of its first fault set to `value`.

    `MISSING` takes the field out.
    """
    plan = next(plan for _, plan in PLANS if len(plan.faults) > 1)
    data = json.loads(plan_json(plan))
    first: dict[str, object] = data["faults"][0]
    if value is MISSING:
        del first[field]
    else:
        first[field] = value
    return json.dumps(data)


MISSING = object()


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("target", MISSING),
        ("where", "inbox.accept"),
        ("kind", "nap"),
        ("side", "during"),
        ("at", "soon"),
        ("size", "long"),
        ("target", 7),
        ("at", 10.0**9),
        ("at", True),
        ("size", False),
    ],
    ids=[
        "missing field",
        "unknown field",
        "unknown kind",
        "unknown side",
        "at not a number",
        "size not a number",
        "target not text",
        "out of order",
        "at true",
        "size false",
    ],
)
def test_a_saved_plan_that_no_longer_fits_fails_loudly(
    field: str, value: object
) -> None:
    with pytest.raises(ValueError):
        read_plan(_saved(field, value))


@pytest.mark.parametrize(
    "text",
    [
        "5",
        '{"seed": 1, "faults": null}',
        '{"seed": "x", "faults": []}',
        '{"seed": true, "faults": []}',
        '{"seed": 1, "faults": [["kind", "at", "side", "target", "size"]]}',
    ],
    ids=["no object", "faults null", "seed text", "seed true", "fault a list"],
)
def test_a_saved_plan_of_the_wrong_shape_fails_with_a_value_error(text: str) -> None:
    # A wrong shape must name itself as a plan that does not fit, not fail
    # as a bug elsewhere, so the saved plans' test can say which file.
    with pytest.raises(ValueError):
        read_plan(text)


def test_every_timed_fault_falls_in_the_stretch() -> None:
    for kind in KINDS:
        if kind == "kill":
            continue
        for stretch, fault in _of(kind):
            assert 0 <= fault.at <= stretch.days * DAY_S, kind


def test_a_lie_or_a_break_on_a_message_s_turn_is_at_its_message() -> None:
    on_jobs: list[float] = []
    for kind in ("lie", "break"):
        for stretch, fault in _of(kind):
            if kind == "lie":
                tag = next(
                    t.tag
                    for t in stretch.turns
                    for step in t.steps
                    for c in step
                    if c.call_id == fault.target
                )
            else:
                tag = str(fault.target).partition("#")[0]
            sent = [
                m.at_s
                for m in (*stretch.messages, *stretch.barrier)
                if m.text.startswith(f"[{tag}] ")
            ]
            if sent:
                assert fault.at == sent[0]
            else:
                assert fault.at not in {m.at_s for m in stretch.messages}
                on_jobs.append(fault.at)
    # A job's turn plays on every run, so its faults are spread over the days.
    assert {int(at // DAY_S) for at in on_jobs} == {0, 1}
