"""A job written as its table: it reads back as the same job, with defaults left out."""

import dataclasses

import pytest

from lamplighter.core import (
    changed_keys,
    dollars_of,
    job_keys,
    table_text,
    with_job_added,
    with_job_keys,
    without_job,
)
from lamplighter.ports import (
    CodingJobLimits,
    Failure,
    JobLimits,
    JobsFile,
    ScheduledJob,
    read_jobs_file,
)

LIMITS = JobLimits(
    max_steps=30,
    max_seconds=600,
    max_micro_dollars=1_000_000,
    coding=CodingJobLimits(
        repos=("shop",), max_steps=80, max_seconds=1_800, max_micro_dollars=3_000_000
    ),
)
HEAD = 'v = 1\nzone = "Pacific/Auckland"\n'
TABLES = [
    'id = "notes"\ntimes = ["07:30"]\nbrief = "Read my notes."',
    'id = "notes"\ntimes = ["19:00", "07:30"]\ndays = ["fri", "mon"]\nbrief = "B"',
    'id = "notes"\nevery_minutes = 30\nbrief = "B"\nchannel = "terminal"',
    'id = "notes"\nonce = "2027-01-04 09:00"\nbrief = "B"\nchannel = "phone"',
    'id = "notes"\nonce = "2027-01-04 09:00"\nbrief = "Say \\"hi\\" \\\\ \\u0007"',
    'id = "notes"\ntimes = ["07:30"]\nbrief = "B"\nprivate = true\nchannel = "mac"',
    'id = "notes"\ntimes = ["07:30"]\nbrief = "B"\noutside = true\ncatch_up_hours = 0'
    "\nwait_hours = 3\nmax_steps = 5\nmax_seconds = 60\nmax_dollars = 0.333333",
    'id = "notes"\ntimes = ["07:30"]\nbrief = "B"\nenabled = false\n'
    'paused_at = "2026-12-17T09:00:00.000Z"\ncheck = "notes-ok"\nwake_test = "w"',
    'id = "notes"\ntimes = ["07:30"]\nbrief = "B"\n'
    'wake_on_change = ["https://example.com/a"]\n'
    'connector_tools = ["mail__send", "mail__read"]',
    'id = "notes"\ntimes = ["07:30"]\nbrief = "B"\ncode = "shop"\nbase = "dev"'
    "\nmax_steps = 70",
    'id = "notes"\ntimes = ["07:30"]\nbrief = "B"\npermission_mode = "read_only"'
    '\ntelling = "news_or_problem"',
    'id = "notes"\ntimes = ["07:30"]\nbrief = "B"\nskill = "weekly-report"',
    'id = "notes"\ntimes = ["07:30"]\nbrief = "B"\nfrom_chat = "chat-1"',
]


def read(text: str) -> JobsFile:
    found = read_jobs_file(text.encode(), LIMITS)
    assert not isinstance(found, Failure), found
    return found


def one(table: str) -> ScheduledJob:
    return read(f"{HEAD}[[jobs]]\n{table}\n").jobs[0]


@pytest.mark.parametrize("table", TABLES)
def test_a_job_s_table_reads_back_as_the_same_job(table: str) -> None:
    job = one(table)
    assert read(HEAD + table_text(job_keys(job, LIMITS))).jobs == (job,)


def test_every_default_is_left_out() -> None:
    job = one(TABLES[0])
    assert job_keys(job, LIMITS) == {
        "id": "notes",
        "times": ["07:30"],
        "brief": "Read my notes.",
    }


def test_a_coding_job_s_budgets_are_left_out_at_the_code_limits() -> None:
    job = one('id = "notes"\ntimes = ["07:30"]\nbrief = "B"\ncode = "shop"')
    assert job.max_steps == 80
    assert "max_steps" not in job_keys(job, LIMITS)


def test_dollars_read_back_as_the_exact_millionths() -> None:
    # 249 millionths as a float, times a million, is a hair under 249.
    for micro in (1, 249, 333_333, 700_001, 999_999, 1_000_000):
        written = table_text({"id": "a", "max_dollars": dollars_of(micro)})
        assert written.endswith(f"max_dollars = {dollars_of(micro)!r}\n")
        text = f'{HEAD}[[jobs]]\nid = "a"\ntimes = ["07:30"]\nbrief = "B"\n'
        text += f"max_dollars = {dollars_of(micro)!r}\n"
        assert read(text).jobs[0].max_micro_dollars == micro


def test_changed_keys_set_what_moved_and_take_away_what_went() -> None:
    before = {"id": "a", "times": ["07:30"], "days": ["mon"], "brief": "B"}
    after = {"id": "a", "every_minutes": 30, "brief": "B"}
    assert changed_keys(before, after) == {
        "every_minutes": "30",
        "times": None,
        "days": None,
    }


def test_a_job_added_comes_last_and_keeps_every_line() -> None:
    text = f"{HEAD}# mine\n[[jobs]]\n{TABLES[2]}\n"
    added = dataclasses.replace(one(TABLES[0]), id="other")
    new = with_job_added(text, read(text), added, LIMITS)
    assert new is not None
    assert new.startswith(text)
    assert [job.id for job in read(new).jobs] == ["notes", "other"]


def test_a_job_added_after_an_open_string_is_refused() -> None:
    text = f'{HEAD}[[jobs]]\n{TABLES[0]}\nbase = """\n'
    in_force = read(f"{HEAD}[[jobs]]\n{TABLES[0]}\n")
    assert with_job_added(text, in_force, one(TABLES[3]), LIMITS) is None


def test_a_job_taken_out_leaves_the_others_and_their_comments() -> None:
    second = TABLES[2].replace('"notes"', '"second"')
    text = f"{HEAD}[[jobs]]\n{TABLES[0]}\n\n# the second\n[[jobs]]\n{second}\n"
    new = without_job(text, read(text), "notes", LIMITS)
    assert new == f"{HEAD}# the second\n[[jobs]]\n{second}\n"
    assert without_job(text, read(text), "nothing", LIMITS) is None


def test_a_change_through_the_keys_reads_as_the_changed_job() -> None:
    text = f"{HEAD}[[jobs]]\n{TABLES[1]}  # weekdays only\n"
    before = read(text).jobs[0]
    after = one(TABLES[2])
    keys = changed_keys(job_keys(before, LIMITS), job_keys(after, LIMITS))
    new = with_job_keys(text, read(text), after, keys, LIMITS)
    assert new is not None
    assert read(new).jobs == (after,)
    # The brief did not change, so its line keeps your comment.
    assert 'brief = "B"  # weekdays only' in new
