"""A change to one job's keys in the jobs file's text, with every other line kept."""

import dataclasses

import pytest

from lamplighter.core import with_job_keys
from lamplighter.ports import Failure, JobsFile, read_jobs_file
from tests.schedule_kit import RUN_LIMITS

AT = "2026-12-17T09:00:00.000Z"
PAUSE = {"enabled": "false", "paused_at": f'"{AT}"'}
ON = {"enabled": None, "paused_at": None}

TEXT = """v = 1
zone = "UTC"  # my zone

# Notes first.
[[jobs]]
id = "notes"
times = ["07:30"]
brief = "Read my made-up notes."
enabled = true   # on for now

[[jobs]]
id = "water"
every_minutes = 60
brief = "Remind me to drink water."
# The plants come last.

[[jobs]]
id = "plants"
once = "2026-12-20 09:00"
brief = "Water the made-up plants."
"""


def read(text: str) -> JobsFile:
    found = read_jobs_file(text.encode("utf-8"), RUN_LIMITS)
    assert not isinstance(found, Failure), found
    return found


def paused(text: str, job_id: str) -> str | None:
    in_force = read(text)
    (job,) = (one for one in in_force.jobs if one.id == job_id)
    changed = dataclasses.replace(job, enabled=False, paused_at=AT)
    return with_job_keys(text, in_force, changed, PAUSE, RUN_LIMITS)


def test_a_job_s_keys_are_set_and_every_other_line_is_kept() -> None:
    new = paused(TEXT, "water")
    assert new is not None
    assert new == TEXT.replace(
        "# The plants come last.\n",
        f'# The plants come last.\nenabled = false\npaused_at = "{AT}"\n',
    )
    jobs = read(new).jobs
    assert [(job.id, job.enabled, job.paused_at) for job in jobs] == [
        ("notes", True, None),
        ("water", False, AT),
        ("plants", True, None),
    ]


def test_a_key_already_written_is_written_again_in_one_line() -> None:
    new = paused(TEXT, "notes")
    assert new is not None
    assert "enabled = true   # on for now\n" not in new
    assert new.count("enabled") == 1
    assert new.index("enabled = false") < new.index('id = "water"')
    # The blank line between the tables stays where it was.
    assert f'paused_at = "{AT}"\n\n[[jobs]]\nid = "water"' in new


def test_the_last_job_of_a_text_with_no_last_newline_is_changed() -> None:
    new = paused(TEXT.rstrip("\n"), "plants")
    assert new is not None
    assert new.endswith(
        f'brief = "Water the made-up plants."\nenabled = false\npaused_at = "{AT}"\n'
    )


def test_keys_taken_away_turn_the_job_back_on() -> None:
    off = paused(TEXT, "water")
    assert off is not None
    in_force = read(off)
    water = in_force.jobs[1]
    on = dataclasses.replace(water, enabled=True, paused_at=None)
    back = with_job_keys(off, in_force, on, ON, RUN_LIMITS)
    assert back == TEXT


@pytest.mark.parametrize(
    "brief",
    [
        # A line of the brief that looks like the key would be taken away.
        '"""Check the switch.\nenabled = true\n"""',
        # A header inside the brief would count as a job's table.
        '"""Make a list.\n[[jobs]]\n"""',
    ],
)
def test_a_text_that_would_change_more_than_the_keys_is_left_alone(brief: str) -> None:
    text = TEXT.replace('"Read my made-up notes."', brief)
    assert paused(text, "notes") is None


def test_a_job_not_in_force_is_not_found() -> None:
    in_force = read(TEXT)
    other = dataclasses.replace(in_force.jobs[0], id="tea", enabled=False)
    assert with_job_keys(TEXT, in_force, other, PAUSE, RUN_LIMITS) is None
