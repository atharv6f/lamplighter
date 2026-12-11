"""The `soak` session's plan, drawn from its seed, and its jobs file and check."""

import itertools
import subprocess
from datetime import UTC, datetime, timedelta, tzinfo
from pathlib import Path
from zoneinfo import ZoneInfo

from lamplighter.ports.jobs_file import JobsFile, read_jobs_file
from scripts.trial.soak_plan import (
    CHECK_NAME,
    CHECK_SCRIPT,
    JOB_ID,
    JOBS_FILE,
    NIGHT,
    SoakPlan,
    arm_line,
    cancel_lines,
    draw_soak,
    night_windows,
)
from tests.test_job_runs import LIMITS

STAMP = "20261205T010000Z"
PACIFIC = ZoneInfo("America/Los_Angeles")
# A soak that starts at noon on the US west coast.
BEGAN = datetime(2026, 12, 5, 12, 0, tzinfo=PACIFIC).astimezone(UTC)


def _spans(plan: SoakPlan) -> list[tuple[datetime, datetime]]:
    faults = [*plan.sleeps, *plan.drops]
    return [(f.at, f.ends) for f in faults] + [(at, at) for at in plan.kills]


def _holds_its_rules(plan: SoakPlan, zone: tzinfo) -> None:
    began = plan.began
    assert len(plan.kills) == 8 and len(plan.sleeps) == 6 and len(plan.drops) == 3
    for block, at in enumerate(plan.kills):
        start = began + block * timedelta(hours=6)
        assert start + timedelta(minutes=30) <= at <= start + timedelta(hours=6)
    for fault in plan.sleeps:
        assert 20 * 60 <= fault.seconds <= 60 * 60
    for fault in plan.drops:
        assert 2 * 60 <= fault.seconds <= 10 * 60
    for fault in (*plan.sleeps, *plan.drops):
        assert fault.seconds == int(fault.seconds) and fault.at.microsecond == 0
        local_start, local_end = fault.at.astimezone(zone), fault.ends.astimezone(zone)
        assert local_start.date() == local_end.date()
        assert NIGHT[0] <= local_start.time() and local_end.time() <= NIGHT[1]
        assert began + timedelta(minutes=30) <= fault.at
        assert fault.ends <= began + timedelta(hours=71)
        # Its end, in your zone's clock time, names one instant only.
        local_end = local_end.replace(fold=1 - local_end.fold)
        assert local_end.astimezone(UTC) == fault.ends
    apart = timedelta(minutes=20)
    for (a, a_end), (b, b_end) in itertools.combinations(_spans(plan), 2):
        assert a_end + apart <= b or b_end + apart <= a
    # In UTC, so time added to each is real time across a change of the
    # clocks.
    for at, end in _spans(plan):
        assert at.tzinfo is UTC and end.tzinfo is UTC
    assert [s.at for s in plan.sleeps] == sorted(s.at for s in plan.sleeps)
    assert [d.at for d in plan.drops] == sorted(d.at for d in plan.drops)


def test_a_start_in_your_zone_draws_the_plan_of_its_instant_in_utc() -> None:
    local = draw_soak(7, STAMP, BEGAN.astimezone(PACIFIC), PACIFIC)
    assert local == draw_soak(7, STAMP, BEGAN, PACIFIC)
    assert local.began.tzinfo is UTC and local.lines[0].at.tzinfo is UTC
    assert local.ends == local.began + timedelta(hours=72)


def test_a_seed_draws_one_plan_and_another_seed_another() -> None:
    first = draw_soak(7, STAMP, BEGAN, PACIFIC)
    assert draw_soak(7, STAMP, BEGAN, PACIFIC) == first
    other = draw_soak(8, STAMP, BEGAN, PACIFIC)
    assert other.kills != first.kills and other.sleeps != first.sleeps
    assert other.drops != first.drops


def test_every_plan_keeps_its_faults_at_night_and_apart() -> None:
    zones: tuple[tzinfo, ...] = (PACIFIC, ZoneInfo("Asia/Kolkata"), UTC)
    for seed, zone, hour in itertools.product(range(40), zones, (0, 3, 12, 23)):
        began = datetime(2026, 12, 5, hour, 17, 31, tzinfo=zone).astimezone(UTC)
        _holds_its_rules(draw_soak(seed, STAMP, began, zone), zone)


def test_a_soak_that_starts_at_night_draws_a_plan_for_every_seed() -> None:
    # A start at night leaves a scrap of that night, 2 whole nights and a
    # scrap of the last, where faults placed early can leave no room for a
    # long sleep. This seed's first draw is one of those.
    began = datetime(2026, 7, 17, 4, 18, 20, tzinfo=UTC)
    _holds_its_rules(draw_soak(416098, STAMP, began, UTC), UTC)
    for seed, hour in itertools.product(range(150), (1, 2, 3, 4)):
        began = datetime(2026, 7, 17, hour, 48, tzinfo=UTC)
        _holds_its_rules(draw_soak(seed, STAMP, began, UTC), UTC)


def test_no_wake_falls_in_the_hour_the_clocks_go_back() -> None:
    # On 1 November 2026, US clocks go back at 02:00, so 01:00 to 02:00
    # comes twice that night, and a wake armed at a clock time in it would
    # name two instants. On 25 October 2026, central European clocks go
    # back at 03:00, so a sleep from before 02:00 can end in the hour that
    # comes twice.
    berlin = ZoneInfo("Europe/Berlin")
    starts = (
        (datetime(2026, 10, 31, 12, 0, tzinfo=PACIFIC), PACIFIC),
        (datetime(2026, 10, 24, 12, 0, tzinfo=berlin), berlin),
    )
    for (began, zone), seed in itertools.product(starts, range(200)):
        _holds_its_rules(draw_soak(seed, STAMP, began, zone), zone)


def test_a_start_part_way_through_a_second_draws_whole_seconds() -> None:
    began = datetime(2026, 12, 5, 3, 10, 0, 654321, tzinfo=PACIFIC)
    for seed in range(40):
        plan = draw_soak(seed, STAMP, began, PACIFIC)
        assert plan.began == began.astimezone(UTC).replace(microsecond=0)
        assert all(at.microsecond == 0 for at in plan.kills)
        _holds_its_rules(plan, PACIFIC)


def test_the_lines_come_every_hour_from_half_an_hour_in() -> None:
    plan = draw_soak(7, STAMP, BEGAN, PACIFIC)
    assert len(plan.lines) == 72
    assert [line.at - BEGAN for line in plan.lines] == [
        timedelta(minutes=30) + n * timedelta(hours=1) for n in range(72)
    ]
    ids = [line.native_id for line in plan.lines]
    assert len(set(ids)) == 72 and all(STAMP in native_id for native_id in ids)
    assert len({line.text for line in plan.lines}) == 72


def test_a_night_cut_by_the_soak_keeps_its_part_inside() -> None:
    # Starting at 03:00 leaves 2 hours of the first night, less the first
    # half hour; the last ends an hour before the soak does.
    began = datetime(2026, 12, 5, 3, 0, tzinfo=PACIFIC)
    windows = night_windows(began.astimezone(UTC), PACIFIC)
    local = [(a.astimezone(PACIFIC), b.astimezone(PACIFIC)) for a, b in windows]
    assert [(a.day, a.hour, a.minute, b.hour) for a, b in local] == [
        (5, 3, 30, 5),
        (6, 1, 0, 5),
        (7, 1, 0, 5),
        (8, 1, 0, 2),
    ]


def test_a_night_that_the_clocks_go_back_in_is_an_hour_longer() -> None:
    # On 1 November 2026, US clocks go back at 02:00.
    began = datetime(2026, 10, 31, 12, 0, tzinfo=PACIFIC).astimezone(UTC)
    first = night_windows(began, PACIFIC)[0]
    assert first[1] - first[0] == timedelta(hours=5)


def test_the_jobs_file_is_one_the_service_reads() -> None:
    read = read_jobs_file(JOBS_FILE.encode(), LIMITS)
    assert isinstance(read, JobsFile)
    [job] = read.jobs
    assert (job.id, job.every_minutes, job.channel, job.check) == (
        JOB_ID,
        15,
        "telegram",
        CHECK_NAME,
    )
    # A shell command in a job waits for your yes, so the trial is never quiet.
    # The time comes from the job's message, not from running `date`.
    assert "the due time as the line above gives it" in job.brief
    assert "only the file tools read_file, write_file and edit_file" in job.brief
    assert "never a shell command" in job.brief


def _check(folder: Path, log: str | None) -> tuple[int, str]:
    if log is not None:
        (folder / "soak").mkdir()
        (folder / "soak" / "log.txt").write_text(log)
    ran = subprocess.run(
        ["/bin/bash", "-c", CHECK_SCRIPT, "check", "{}"],
        cwd=folder,
        capture_output=True,
        text=True,
        check=False,
    )
    return ran.returncode, ran.stdout.strip()


_ONCE = "The last line of soak/log.txt is in it once."


def test_the_check_passes_a_last_line_there_once(tmp_path: Path) -> None:
    lines = "soak 2026-12-05 01:15\nsoak 2026-12-05 01:30\n"
    assert _check(tmp_path, lines) == (0, _ONCE)


def test_the_check_fails_a_last_line_there_twice(tmp_path: Path) -> None:
    lines = "soak 2026-12-05 01:15\nsoak 2026-12-05 01:30\nsoak 2026-12-05 01:15\n"
    assert _check(tmp_path, lines) == (
        1,
        "The last line of soak/log.txt is in it 2 times: soak 2026-12-05 01:15",
    )


def test_a_line_twice_from_an_earlier_run_passes_the_runs_after(
    tmp_path: Path,
) -> None:
    # The run due at 01:15 was done twice; the run due at 01:30 did its job.
    lines = "soak 2026-12-05 01:15\nsoak 2026-12-05 01:15\nsoak 2026-12-05 01:30\n"
    assert _check(tmp_path, lines) == (0, _ONCE)


def test_the_check_matches_whole_lines_only(tmp_path: Path) -> None:
    # A line that holds the last line inside it is another line.
    lines = "soak 2026-12-05 01:15 again\nsoak 2026-12-05 01:15\n"
    assert _check(tmp_path, lines) == (0, _ONCE)


def test_the_check_fails_a_log_missing_or_empty(tmp_path: Path) -> None:
    assert _check(tmp_path, None) == (1, "soak/log.txt is missing or empty.")
    empty = tmp_path / "empty"
    empty.mkdir()
    assert _check(empty, "") == (1, "soak/log.txt is missing or empty.")


def test_the_arm_line_names_each_wake_in_your_zone_in_pmset_s_form() -> None:
    plan = draw_soak(7, STAMP, BEGAN, PACIFIC)
    line = arm_line(plan, PACIFIC)
    assert line.startswith("sudo sh -c '") and line.endswith("'")
    for sleep in plan.sleeps:
        wake = sleep.ends.astimezone(PACIFIC)
        assert f'pmset schedule wake "{wake:%m/%d/%y %H:%M:%S}"' in line
    assert line.count("pmset schedule wake") == 6


def test_only_the_wakes_still_ahead_are_cancelled() -> None:
    plan = draw_soak(7, STAMP, BEGAN, PACIFIC)
    third = plan.sleeps[2].ends
    lines = cancel_lines(plan, PACIFIC, third)
    assert len(lines) == 3
    wake = plan.sleeps[3].ends.astimezone(PACIFIC)
    assert lines[0] == f'sudo pmset schedule cancel wake "{wake:%m/%d/%y %H:%M:%S}"'
    assert cancel_lines(plan, PACIFIC, plan.sleeps[-1].ends) == []
