"""The stretches seeds draw: pure, over their whole ranges, read as drawn."""

import json
from collections import Counter
from dataclasses import asdict

from lamplighter.adapters.made_up_world import MadeUpWorld, WorldTools
from lamplighter.ports import (
    CLAIMS,
    AtTimes,
    Every,
    job_from_json,
    job_json,
    told_text,
)
from tests.fake_clock import FakeClock
from tests.sim.stretch import DAY_S, DAYS, Message, draw_stretch, scheduled

SEEDS = range(400)
REPOS = None
STRETCHES = [draw_stretch(seed) for seed in SEEDS]


def _tag(text: str) -> str:
    return text[1 : text.index("]")]


def test_a_seed_always_draws_the_same_stretch() -> None:
    assert draw_stretch(4817) == draw_stretch(4817)
    assert draw_stretch(4817) != draw_stretch(4818)


def test_a_stretch_writes_as_json() -> None:
    # json.dumps raises for anything but plain values, such as a time or a set.
    for stretch in STRETCHES:
        json.dumps(asdict(stretch))


def test_the_messages_are_in_order_and_fill_their_range() -> None:
    counts: set[int] = set()
    days: set[int] = set()
    for stretch in STRETCHES:
        times = [m.at_s for m in stretch.messages]
        counts.add(len(times))
        days |= {int(at // DAY_S) for at in times}
        assert times == sorted(times)
        assert all(0 < at < DAYS * DAY_S for at in times)
    assert counts == set(range(3, 13))
    assert days == {0, 1}


def test_you_chat_at_the_terminal_in_some_stretches() -> None:
    chats = {stretch.terminal_chats for stretch in STRETCHES}
    assert chats == {True, False}
    for stretch in STRETCHES:
        places = {m.place for m in stretch.messages}
        if not stretch.terminal_chats:
            assert places == {"telegram"}
    at_terminal = [m for s in STRETCHES for m in s.messages if m.place == "terminal"]
    assert {m.kind for m in at_terminal} == {"say", "stop"}


def test_one_message_in_seven_is_a_command_or_an_older_answer() -> None:
    messages = [m for stretch in STRETCHES for m in stretch.messages]
    others = [m for m in messages if m.kind != "say"]
    # The seeds are fixed, so the share is too: 1 in 7 is 0.143.
    assert 0.12 < len(others) / len(messages) < 0.17
    assert {(m.place, m.kind) for m in others} == {
        ("telegram", "stop"),
        ("telegram", "new"),
        ("telegram", "answer_older"),
        ("terminal", "stop"),
    }
    texts = {m.kind: m.text for m in others}
    assert (texts["stop"], texts["new"]) == ("/stop", "/new")


def _has_older_session(before: tuple[Message, ...]) -> bool:
    kinds = [m.kind for m in before if m.place == "telegram"]
    news = [place for place, kind in enumerate(kinds) if kind == "new"]
    return bool(news) and any(
        kind in ("say", "answer_older") for kind in kinds[: news[-1]]
    )


def test_an_older_answer_has_an_older_session_to_answer() -> None:
    for stretch in STRETCHES:
        for place, message in enumerate(stretch.messages):
            if message.kind == "answer_older":
                assert _has_older_session(stretch.messages[:place]), stretch.seed


def test_the_jobs_fill_their_range() -> None:
    seen: Counter[str] = Counter()
    for stretch in STRETCHES:
        jobs = stretch.jobs
        seen[f"{len(jobs)} jobs"] += 1
        seen[f"{sum(job.kept_here for job in jobs)} kept here"] += 1
        seen[f"{sum(job.check is not None for job in jobs)} checked"] += 1
        for job in jobs:
            assert (job.every_minutes is None) != (job.daily_at is None)
            assert job.brief.startswith(f"[{job.job_id}] ")
            seen[f"every {job.every_minutes or 'day'}"] += 1
            seen[f"catch up {job.catch_up_hours}"] += 1
            if job.daily_at is not None:
                seen[f"daily at {job.daily_at}"] += 1
    assert set(seen) >= {
        "1 jobs",
        "3 jobs",
        "0 kept here",
        "1 kept here",
        "0 checked",
        "2 checked",
        "every 15",
        "every 60",
        "every day",
        "catch up 0",
        "catch up 12",
    }
    assert not {"0 jobs", "4 jobs", "2 kept here", "3 checked"} & set(seen)
    assert sum(key.startswith("daily at") for key in seen) > 50


def test_the_jobs_are_saved_as_drawn_and_read_as_jobs() -> None:
    for stretch in STRETCHES:
        for drawn, job in zip(stretch.jobs, scheduled(stretch), strict=False):
            assert job_from_json(job_json(job)) == job, stretch.seed
            assert job.zone == stretch.zone
            assert job.id == drawn.job_id
            assert told_text(job) == drawn.brief
            every, at = drawn.every_minutes, drawn.daily_at
            assert job.starts == ((AtTimes((at,)) if at else Every(every or 0)),)
            assert job.catch_up_hours == drawn.catch_up_hours
            assert job.kept_here == drawn.kept_here
            assert job.channel == ("terminal" if drawn.kept_here else "telegram")
            assert job.check == (drawn.check or CLAIMS)


def test_each_tag_has_one_turn() -> None:
    steps: set[int] = set()
    for stretch in STRETCHES:
        tagged = [m.text for m in stretch.messages if m.kind in ("say", "answer_older")]
        tags = [_tag(text) for text in tagged]
        tags += [job.job_id for job in stretch.jobs]
        tags += [_tag(m.text) for m in stretch.barrier]
        assert [turn.tag for turn in stretch.turns] == tags
        for turn in stretch.turns:
            if not turn.tag.startswith("last-"):
                steps.add(len(turn.steps))
            assert all(1 <= len(step) <= 2 for step in turn.steps)
            assert turn.text.startswith(f"[{turn.tag}] ")
    assert steps == {0, 1, 2, 3}


def test_a_last_message_s_turn_is_a_text_alone() -> None:
    for stretch in STRETCHES:
        last = stretch.turns[-len(stretch.barrier) :]
        assert all(turn.steps == () for turn in last)


def test_no_two_calls_of_a_stretch_share_an_id_or_a_change() -> None:
    for stretch in STRETCHES:
        calls = [c for turn in stretch.turns for step in turn.steps for c in step]
        assert len({c.call_id for c in calls}) == len(calls)
        changes = {(c.tool, json.dumps(c.arguments, sort_keys=True)) for c in calls}
        assert len(changes) == len(calls)


def test_the_calls_cover_every_action_class_and_every_answer() -> None:
    tools = WorldTools(MadeUpWorld(), FakeClock())
    classes = {entry.spec.name: entry.action_class for entry in tools.list_tools()}
    calls = [
        c
        for stretch in STRETCHES
        for turn in stretch.turns
        for step in turn.steps
        for c in step
    ]
    assert {classes[c.tool] for c in calls} == {
        "read",
        "reversible_write",
        "compensable",
        "irreversible",
        "external_message",
    }
    assert {c.answer for c in calls} == {"yes", "no", "none", "late", "wrong"}


def test_every_place_you_chat_at_gets_a_last_message_at_the_end() -> None:
    zones: set[str] = set()
    for stretch in STRETCHES:
        zones.add(stretch.zone)
        places = ["telegram", "terminal"] if stretch.terminal_chats else ["telegram"]
        assert [m.place for m in stretch.barrier] == places
        assert all(m.at_s == DAYS * DAY_S for m in stretch.barrier)
    assert zones == {"Pacific/Auckland", "America/New_York"}


def test_half_the_stretches_have_a_check_of_your_email() -> None:
    checks = [stretch.check for stretch in STRETCHES if stretch.check is not None]
    assert 150 < len(checks) < 250
    for check in checks:
        assert len(check.mail_at_s) == len(check.finds) >= 4
        assert list(check.mail_at_s) == sorted(check.mail_at_s)
        assert check.mail_at_s[0] > 0 and check.mail_at_s[-1] < DAYS * DAY_S + 61
    assert {count for check in checks for count in check.finds} == {0, 1, 2}
    for stretch in STRETCHES:
        watched = [job for job in scheduled(stretch) if job.watch is not None]
        assert len(watched) == (0 if stretch.check is None else 1)
