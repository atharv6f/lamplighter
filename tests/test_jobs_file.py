"""The jobs file's reader: every refusal of the spec's table, and the defaults."""

import json
from collections.abc import Iterator

import pytest

from lamplighter.ports import (
    CodingJobLimits,
    Failure,
    JobLimits,
    JobsFile,
    ScheduledJob,
    is_zone,
    job_from_json,
    job_hash,
    job_json,
    jobs_file,
    read_jobs_file,
)

ID_RULE = (
    "id must be 1 to 40 characters of a to z, 0 to 9 and -, starting with a letter"
)
DAYS_RULE = (
    "days must be a list of 1 to 7 different days of mon, tue, wed, thu, fri, sat, sun"
)
LIMITS = JobLimits(max_steps=30, max_seconds=600, max_micro_dollars=1_000_000)
HEAD = 'v = 1\nzone = "Pacific/Auckland"\n'
ONCE_RULE = "once must be a local time YYYY-MM-DD HH:MM, in the years 2000 to 2999"
TOOLS_RULE = (
    "connector_tools must be a list of 0 to 64 different connector tool names,"
    " each <server>__<tool>"
)
# A name of 65 characters, one past the most a mapping file allows.
LONG_NAME = "notes__" + "a" * 58
SIXTY_FIVE = ", ".join(f'"notes__tool{place}"' for place in range(65))
JOB = '[[jobs]]\nid = "morning-notes"\ntimes = ["07:30"]\nbrief = "Read my notes."\n'


WAKE_URLS = (
    "wake_on_change must be a list of 1 to 5 different https:// addresses"
    " of at most 2,000 characters"
)


def read(text: str) -> JobsFile:
    found = read_jobs_file(text.encode(), LIMITS)
    assert not isinstance(found, Failure), found
    return found


def problem(text: str | bytes) -> str:
    data = text.encode() if isinstance(text, str) else text
    found = read_jobs_file(data, LIMITS)
    assert isinstance(found, Failure), found
    assert found.kind == "invalid_input"
    return found.message


def one_job(*lines: str) -> str:
    return HEAD + "[[jobs]]\n" + "".join(line + "\n" for line in lines)


def test_the_spec_s_example_reads_with_every_default_filled_in() -> None:
    text = (
        HEAD
        + JOB
        + 'days = ["fri", "mon"]\n'
        + '[[jobs]]\nid = "tidy-downloads"\nevery_minutes = 360\n'
        + 'brief = "  List old files.  "\nchannel = "terminal"\ncatch_up_hours = 0\n'
    )
    found = read(text)
    assert found.zone == "Pacific/Auckland"
    assert found.jobs == (
        ScheduledJob(
            id="morning-notes",
            times=("07:30",),
            days=("mon", "fri"),
            every_minutes=None,
            once=None,
            brief="Read my notes.",
            channel="telegram",
            private=False,
            outside=False,
            catch_up_hours=12,
            wait_hours=72,
            max_steps=30,
            max_seconds=600,
            max_micro_dollars=1_000_000,
            enabled=True,
            check="claims",
            wake_test=None,
            wake_on_change=None,
        ),
        ScheduledJob(
            id="tidy-downloads",
            times=None,
            days=None,
            every_minutes=360,
            once=None,
            brief="List old files.",
            channel="terminal",
            private=False,
            outside=False,
            catch_up_hours=0,
            wait_hours=72,
            max_steps=30,
            max_seconds=600,
            max_micro_dollars=1_000_000,
            enabled=True,
            check="claims",
            wake_test=None,
            wake_on_change=None,
        ),
    )
    assert len(found.hash) == 64


def test_a_times_job_with_no_days_runs_every_day_and_its_times_are_sorted() -> None:
    (job,) = read(one_job('id = "a"', 'times = ["23:00", "01:05"]', 'brief = "x"')).jobs
    assert job.times == ("01:05", "23:00")
    assert job.days == ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def test_a_private_job_may_use_your_accounts_and_wait_for_a_page() -> None:
    (job,) = read(
        one_job(
            'id = "a"',
            'times = ["07:30"]',
            'brief = "x"',
            "private = true",
            'channel = "mac"',
            'connector_tools = ["notes__find"]',
            'wake_on_change = ["https://example.com/"]',
        )
    ).jobs
    assert job.private
    assert job.connector_tools == ("notes__find",)
    assert job.wake_on_change == ("https://example.com/",)


def test_a_file_with_no_jobs_has_none() -> None:
    assert read(HEAD).jobs == ()


def test_budgets_and_dollars_become_the_job_s_own() -> None:
    (job,) = read(
        one_job(
            'id = "a"',
            "every_minutes = 60",
            'brief = "x"',
            "max_steps = 5",
            "max_seconds = 60",
            "max_dollars = 0.2500009",
        )
    ).jobs
    assert (job.max_steps, job.max_seconds, job.max_micro_dollars) == (5, 60, 250_000)


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ("v = 1\nzone = \n", "jobs.toml: not valid TOML near line 2."),
        (b"v = 1\n\xff\n", "jobs.toml: top level: the file is not UTF-8."),
        ('zone = "UTC"\n', "jobs.toml: top level: v must be 1."),
        ('v = 2\nzone = "UTC"\n', "jobs.toml: top level: v must be 1."),
        ('v = true\nzone = "UTC"\n', "jobs.toml: top level: v must be 1."),
        (
            "v = 1\n",
            "jobs.toml: top level: zone must be a time zone name, and not localtime.",
        ),
        (
            'v = 1\nzone = "localtime"\n',
            "jobs.toml: top level: zone must be a time zone name, and not localtime.",
        ),
        (
            'v = 1\nzone = "Mars/Olympus"\n',
            "jobs.toml: top level: zone must be a time zone name, and not localtime.",
        ),
        (
            'v = 1\nzone = "/etc/passwd"\n',
            "jobs.toml: top level: zone must be a time zone name, and not localtime.",
        ),
        (
            'v = 1\nzone = "UTC"\njobs = 3\n',
            "jobs.toml: top level: jobs must be a list of tables.",
        ),
        (
            'v = 1\nzone = "UTC"\njob = []\n',
            "jobs.toml: top level: job is not a key of the jobs file.",
        ),
    ],
)
def test_each_top_level_refusal(text: str | bytes, line: str) -> None:
    assert problem(text) == line


@pytest.mark.parametrize(
    ("lines", "where", "what"),
    [
        (('times = ["07:30"]', 'brief = "x"'), "job 1", "id is required"),
        (
            ('id = "Morning"', 'times = ["07:30"]', 'brief = "x"'),
            "job 1",
            ID_RULE,
        ),
        (
            ('id = "1st"', 'times = ["07:30"]', 'brief = "x"'),
            "job 1",
            ID_RULE,
        ),
        (
            (f'id = "{"a" * 41}"', 'times = ["07:30"]', 'brief = "x"'),
            "job 1",
            ID_RULE,
        ),
        (
            ('id = "a"', "times = []", 'brief = "x"'),
            'job "a"',
            "times must be a list of 1 to 24 different times HH:MM, 00:00 to 23:59",
        ),
        (
            ('id = "a"', 'times = ["24:00"]', 'brief = "x"'),
            'job "a"',
            "times must be a list of 1 to 24 different times HH:MM, 00:00 to 23:59",
        ),
        (
            ('id = "a"', 'times = ["7:30"]', 'brief = "x"'),
            'job "a"',
            "times must be a list of 1 to 24 different times HH:MM, 00:00 to 23:59",
        ),
        (
            ('id = "a"', 'times = ["07:30", "07:30"]', 'brief = "x"'),
            'job "a"',
            "times must be a list of 1 to 24 different times HH:MM, 00:00 to 23:59",
        ),
        (
            (
                'id = "a"',
                "times = ["
                + ", ".join(f'"{h:02d}:00"' for h in range(24))
                + ', "00:30"]',
                'brief = "x"',
            ),
            'job "a"',
            "times must be a list of 1 to 24 different times HH:MM, 00:00 to 23:59",
        ),
        (
            ('id = "a"', 'times = ["07:30"]', 'days = ["mon", "mon"]', 'brief = "x"'),
            'job "a"',
            DAYS_RULE,
        ),
        (
            ('id = "a"', 'times = ["07:30"]', 'days = ["Mon"]', 'brief = "x"'),
            'job "a"',
            DAYS_RULE,
        ),
        (
            ('id = "a"', 'times = ["07:30"]', "days = []", 'brief = "x"'),
            'job "a"',
            DAYS_RULE,
        ),
        (
            ('id = "a"', "every_minutes = 4", 'brief = "x"'),
            'job "a"',
            "every_minutes must be a whole number from 5 to 1440",
        ),
        (
            ('id = "a"', "every_minutes = 1441", 'brief = "x"'),
            'job "a"',
            "every_minutes must be a whole number from 5 to 1440",
        ),
        (
            ('id = "a"', "every_minutes = 60.0", 'brief = "x"'),
            'job "a"',
            "every_minutes must be a whole number from 5 to 1440",
        ),
        (
            ('id = "a"', "every_minutes = true", 'brief = "x"'),
            'job "a"',
            "every_minutes must be a whole number from 5 to 1440",
        ),
        (
            ('id = "a"', "every_minutes = 7", 'brief = "x"'),
            'job "a"',
            "every_minutes must divide 1440",
        ),
        (
            ('id = "a"', 'once = "9999-12-31 23:59"', 'brief = "x"'),
            'job "a"',
            ONCE_RULE,
        ),
        (
            ('id = "a"', 'once = "1999-12-31 23:59"', 'brief = "x"'),
            'job "a"',
            ONCE_RULE,
        ),
        (
            ('id = "a"', 'once = "2026-12-01 0\u0663:00"', 'brief = "x"'),
            'job "a"',
            ONCE_RULE,
        ),
        (
            ('id = "a"', 'once = "2026-02-30 09:00"', 'brief = "x"'),
            'job "a"',
            ONCE_RULE,
        ),
        (
            ('id = "a"', 'once = "2026-12-01T09:00"', 'brief = "x"'),
            'job "a"',
            ONCE_RULE,
        ),
        (
            ('id = "a"', "once = 2026-12-01 09:00:00", 'brief = "x"'),
            'job "a"',
            ONCE_RULE,
        ),
        (('id = "a"', 'times = ["07:30"]'), 'job "a"', "brief is required"),
        (
            ('id = "a"', 'times = ["07:30"]', 'brief = "   "'),
            'job "a"',
            "brief must be 1 to 4,000 characters, spaces at both ends not counted",
        ),
        (
            ('id = "a"', 'times = ["07:30"]', f'brief = "{"x" * 4001}"'),
            'job "a"',
            "brief must be 1 to 4,000 characters, spaces at both ends not counted",
        ),
        (
            ('id = "a"', 'times = ["07:30"]', 'brief = "x"', 'channel = "email"'),
            'job "a"',
            "channel must be mac, phone, terminal or telegram",
        ),
        (
            # A list cannot be looked up as a place, and is refused, not raised.
            ('id = "a"', 'times = ["07:30"]', 'brief = "x"', 'channel = ["mac"]'),
            'job "a"',
            "channel must be mac, phone, terminal or telegram",
        ),
        (
            ('id = "a"', 'times = ["07:30"]', 'brief = "x"', 'permission_mode = "yes"'),
            'job "a"',
            "permission_mode must be auto, ask or read_only",
        ),
        (
            ('id = "a"', 'times = ["07:30"]', 'brief = "x"', 'telling = "never"'),
            'job "a"',
            "telling must be always or news_or_problem",
        ),
        (
            ('id = "a"', 'times = ["07:30"]', 'brief = "x"', 'skill = "../notes"'),
            'job "a"',
            "skill must be a skill's name: 1 to 64 small letters, digits and hyphens",
        ),
        (
            ('id = "a"', 'times = ["07:30"]', 'brief = "x"', 'from_chat = "../a"'),
            'job "a"',
            "from_chat must be the id of the chat that set the job up",
        ),
        (
            (
                'id = "a"',
                'times = ["07:30"]',
                'brief = "x"',
                "enabled = false",
                'paused_at = "2026-12-17 07:30"',
            ),
            'job "a"',
            "paused_at must be a time as 2026-12-17T07:30:00.000Z",
        ),
        (
            (
                'id = "a"',
                'times = ["07:30"]',
                'brief = "x"',
                'paused_at = "' + "2026-12-17T07:30:00.000Z" + '"',
            ),
            'job "a"',
            "paused_at is only allowed with enabled = false",
        ),
        (
            (
                'id = "a"',
                'times = ["07:30"]',
                'brief = "x"',
                "enabled = true",
                'paused_at = "2026-12-17T07:30:00.000Z"',
            ),
            'job "a"',
            "paused_at is only allowed with enabled = false",
        ),
        (
            (
                'id = "a"',
                'times = ["07:30"]',
                'brief = "x"',
                'channel = "phone"',
                "private = true",
            ),
            'job "a"',
            'private = true needs channel = "mac" or "terminal"',
        ),
        (
            ('id = "a"', 'times = ["07:30"]', 'brief = "x"', "private = 1"),
            'job "a"',
            "private must be true or false",
        ),
        (
            ('id = "a"', 'times = ["07:30"]', 'brief = "x"', 'outside = "no"'),
            'job "a"',
            "outside must be true or false",
        ),
        (
            ('id = "a"', 'times = ["07:30"]', 'brief = "x"', "catch_up_hours = 169"),
            'job "a"',
            "catch_up_hours must be a whole number from 0 to 168",
        ),
        (
            ('id = "a"', 'times = ["07:30"]', 'brief = "x"', "catch_up_hours = true"),
            'job "a"',
            "catch_up_hours must be a whole number from 0 to 168",
        ),
        (
            ('id = "a"', 'times = ["07:30"]', 'brief = "x"', "catch_up_hours = -1"),
            'job "a"',
            "catch_up_hours must be a whole number from 0 to 168",
        ),
        (
            ('id = "a"', 'times = ["07:30"]', 'brief = "x"', "wait_hours = 0"),
            'job "a"',
            "wait_hours must be a whole number from 1 to 168",
        ),
        (
            ('id = "a"', 'times = ["07:30"]', 'brief = "x"', "wait_hours = 169"),
            'job "a"',
            "wait_hours must be a whole number from 1 to 168",
        ),
        (
            ('id = "a"', 'times = ["07:30"]', 'brief = "x"', "max_steps = 31"),
            'job "a"',
            "max_steps must be a whole number from 1 to 30",
        ),
        (
            ('id = "a"', 'times = ["07:30"]', 'brief = "x"', "max_seconds = 0"),
            'job "a"',
            "max_seconds must be a whole number from 1 to 600",
        ),
        (
            ('id = "a"', 'times = ["07:30"]', 'brief = "x"', "max_dollars = 0"),
            'job "a"',
            "max_dollars must be a number above 0 and at most 1",
        ),
        (
            ('id = "a"', 'times = ["07:30"]', 'brief = "x"', "max_dollars = 1.5"),
            'job "a"',
            "max_dollars must be a number above 0 and at most 1",
        ),
        (
            ('id = "a"', 'times = ["07:30"]', 'brief = "x"', "max_dollars = nan"),
            'job "a"',
            "max_dollars must be a number above 0 and at most 1",
        ),
        (
            ('id = "a"', 'times = ["07:30"]', 'brief = "x"', "max_dollars = inf"),
            'job "a"',
            "max_dollars must be a number above 0 and at most 1",
        ),
        (
            ('id = "a"', 'times = ["07:30"]', 'brief = "x"', "enabled = 0"),
            'job "a"',
            "enabled must be true or false",
        ),
        (
            ('id = "a"', 'times = ["07:30"]', 'brief = "x"', "check = true"),
            'job "a"',
            "check must be claims, or a check's name by the rule of an id",
        ),
        (
            ('id = "a"', 'times = ["07:30"]', 'brief = "x"', 'check = "Tidy"'),
            'job "a"',
            "check must be claims, or a check's name by the rule of an id",
        ),
        (
            ('id = "a"', 'times = ["07:30"]', 'brief = "x"', 'wake_test = "a b"'),
            'job "a"',
            "wake_test must be a check's name by the rule of an id, not claims",
        ),
        (
            ('id = "a"', 'times = ["07:30"]', 'brief = "x"', 'wake_test = "claims"'),
            'job "a"',
            "wake_test must be a check's name by the rule of an id, not claims",
        ),
        (
            ('id = "a"', 'times = ["07:30"]', 'brief = "x"', "wake_on_change = []"),
            'job "a"',
            WAKE_URLS,
        ),
        (
            (
                'id = "a"',
                'times = ["07:30"]',
                'brief = "x"',
                'wake_on_change = ["http://example.com/"]',
            ),
            'job "a"',
            WAKE_URLS,
        ),
        (
            (
                'id = "a"',
                'times = ["07:30"]',
                'brief = "x"',
                'wake_on_change = ["https://example.com/", "https://example.com/"]',
            ),
            'job "a"',
            WAKE_URLS,
        ),
        (
            (
                'id = "a"',
                'times = ["07:30"]',
                'brief = "x"',
                "wake_on_change = ["
                + ", ".join(f'"https://e.com/{n}"' for n in range(6))
                + "]",
            ),
            'job "a"',
            WAKE_URLS,
        ),
        (
            (
                'id = "a"',
                'times = ["07:30"]',
                'brief = "x"',
                'wake_on_change = ["https://e.com/' + "x" * 1_987 + '"]',
            ),
            'job "a"',
            WAKE_URLS,
        ),
        (
            ('id = "a"', 'times = ["07:30"]', 'brief = "x"', "wake_on_change = [7]"),
            'job "a"',
            WAKE_URLS,
        ),
        (
            (
                'id = "a"',
                'times = ["07:30"]',
                'brief = "x"',
                'wake_test = "is-new"',
                'wake_on_change = ["https://example.com/"]',
            ),
            'job "a"',
            "wake_test and wake_on_change cannot both be set",
        ),
        (
            ('id = "a"', 'brief = "x"'),
            'job "a"',
            "exactly one of times, every_minutes and once must be set",
        ),
        (
            ('id = "a"', 'times = ["07:30"]', "every_minutes = 60", 'brief = "x"'),
            'job "a"',
            "exactly one of times, every_minutes and once must be set",
        ),
        (
            ('id = "a"', "every_minutes = 60", 'days = ["mon"]', 'brief = "x"'),
            'job "a"',
            "days is only allowed with times",
        ),
        (
            ('id = "a"', 'times = ["07:30"]', 'brief = "x"', "private = true"),
            'job "a"',
            'private = true needs channel = "mac" or "terminal"',
        ),
        (
            ('id = "a"', 'times = ["07:30"]', 'brief = "x"', 'connector_tools = "x"'),
            'job "a"',
            TOOLS_RULE,
        ),
        (
            (
                'id = "a"',
                'times = ["07:30"]',
                'brief = "x"',
                'connector_tools = ["notes"]',
            ),
            'job "a"',
            TOOLS_RULE,
        ),
        (
            (
                'id = "a"',
                'times = ["07:30"]',
                'brief = "x"',
                'connector_tools = ["Notes__find"]',
            ),
            'job "a"',
            TOOLS_RULE,
        ),
        (
            (
                'id = "a"',
                'times = ["07:30"]',
                'brief = "x"',
                'connector_tools = ["notes__find", "notes__find"]',
            ),
            'job "a"',
            TOOLS_RULE,
        ),
        (
            (
                'id = "a"',
                'times = ["07:30"]',
                'brief = "x"',
                f"connector_tools = [{SIXTY_FIVE}]",
            ),
            'job "a"',
            TOOLS_RULE,
        ),
        (
            (
                'id = "a"',
                'times = ["07:30"]',
                'brief = "x"',
                f'connector_tools = ["{LONG_NAME}"]',
            ),
            'job "a"',
            TOOLS_RULE,
        ),
    ],
)
def test_each_refusal_of_a_job(lines: tuple[str, ...], where: str, what: str) -> None:
    assert problem(one_job(*lines)) == f"jobs.toml: {where}: {what}."


def test_the_first_problem_in_file_order_is_the_one_reported() -> None:
    text = (
        HEAD
        + '[[jobs]]\nid = "a"\nevery_minutes = 7\nbrief = ""\n'
        + '[[jobs]]\nid = "b"\nwait_hours = 0\n'
    )
    assert problem(text) == 'jobs.toml: job "a": every_minutes must divide 1440.'


def test_an_id_used_twice_is_refused_after_every_job_reads() -> None:
    assert problem(HEAD + JOB + JOB) == (
        'jobs.toml: job "morning-notes": id is used by another job.'
    )


def test_a_private_job_to_the_terminal_reads() -> None:
    (job,) = read(
        one_job(
            'id = "a"',
            'once = "2026-12-01 09:00"',
            'brief = "x"',
            "private = true",
            'channel = "terminal"',
        )
    ).jobs
    assert job.private


def test_the_hash_is_of_the_bytes_and_moves_with_them() -> None:
    assert read(HEAD + JOB).hash != read(HEAD + JOB + "\n").hash


def test_the_job_s_json_holds_every_field_sorted_with_its_zone() -> None:
    (job,) = read(HEAD + JOB).jobs
    text = job_json(job, "Pacific/Auckland")
    assert text == (
        '{"brief":"Read my notes.","catch_up_hours":12,"channel":"telegram",'
        '"check":"claims",'
        '"days":["mon","tue","wed","thu","fri","sat","sun"],"enabled":true,'
        '"every_minutes":null,"id":"morning-notes","max_micro_dollars":1000000,'
        '"max_seconds":600,"max_steps":30,"once":null,"outside":false,'
        '"private":false,"times":["07:30"],"wait_hours":72,'
        '"wake_on_change":null,"wake_test":null,'
        '"zone":"Pacific/Auckland"}'
    )
    assert len(job_hash(text)) == 64
    assert job_hash(text) != job_hash(job_json(job, "UTC"))


def test_a_job_s_json_gives_the_job_and_its_zone_back() -> None:
    (timed,) = read(HEAD + JOB).jobs
    every = read(
        one_job('id = "b"', "every_minutes = 30", 'brief = "x"', "enabled = false")
    ).jobs[0]
    checked = read(
        one_job(
            'id = "c"',
            "every_minutes = 30",
            'brief = "x"',
            'check = "notes-tidy"',
            'wake_on_change = ["https://example.com/a", "https://example.com/b"]',
        )
    ).jobs[0]
    for job in (timed, every, checked):
        assert job_from_json(job_json(job, "Pacific/Auckland")) == (
            job,
            "Pacific/Auckland",
        )


def test_a_job_s_connector_tools_are_sorted_and_kept_in_its_json() -> None:
    (job,) = read(
        HEAD + JOB + 'connector_tools = ["notes__find", "mail__read_inbox"]\n'
    ).jobs
    assert job.connector_tools == ("mail__read_inbox", "notes__find")
    text = job_json(job, "UTC")
    assert '"connector_tools":["mail__read_inbox","notes__find"]' in text
    assert job_from_json(text) == (job, "UTC")
    # An empty list is the same job as none, with the same text.
    (none,) = read(HEAD + JOB + "connector_tools = []\n").jobs
    assert job_json(none, "UTC") == job_json(read(HEAD + JOB).jobs[0], "UTC")
    assert "connector_tools" not in job_json(none, "UTC")


def test_a_private_job_may_name_an_empty_list_of_connector_tools() -> None:
    (job,) = read(
        one_job(
            'id = "a"',
            'once = "2026-12-01 09:00"',
            'brief = "x"',
            "private = true",
            'channel = "terminal"',
            "connector_tools = []",
        )
    ).jobs
    assert (job.private, job.connector_tools) == (True, ())


def test_a_job_s_json_from_before_checks_reads_with_their_defaults() -> None:
    (job,) = read(HEAD + JOB).jobs
    written = json.loads(job_json(job, "UTC"))
    for key in ("check", "wake_test", "wake_on_change"):
        del written[key]
    assert job_from_json(json.dumps(written)) == (job, "UTC")


def test_a_check_and_a_wake_test_read_as_named() -> None:
    (job,) = read(
        one_job(
            'id = "a"',
            'times = ["07:30"]',
            'brief = "x"',
            'check = "notes-tidy"',
            'wake_test = "is-new"',
        )
    ).jobs
    assert (job.check, job.wake_test, job.wake_on_change) == (
        "notes-tidy",
        "is-new",
        None,
    )
    (urls,) = read(
        one_job(
            'id = "a"',
            'times = ["07:30"]',
            'brief = "x"',
            'wake_on_change = ["https://example.com/b", "https://example.com/a"]',
        )
    ).jobs
    longest = "https://e.com/" + "x" * 1_986
    (at_most,) = read(
        one_job(
            'id = "a"',
            'times = ["07:30"]',
            'brief = "x"',
            f'wake_on_change = ["{longest}"]',
        )
    ).jobs
    assert at_most.wake_on_change == (longest,)
    # Fetched in the order you gave, so a page's place is kept.
    assert urls.wake_on_change == ("https://example.com/b", "https://example.com/a")
    assert urls.check == "claims"


@pytest.mark.parametrize("text", ["[]", '{"id":"a"}', '{"zone":"UTC"}'])
def test_a_json_text_job_json_did_not_make_is_a_bug(text: str) -> None:
    with pytest.raises(ValueError):
        job_from_json(text)


def test_an_order_of_days_and_times_in_the_file_does_not_change_the_job() -> None:
    first = read(
        one_job(
            'id = "a"',
            'times = ["09:00", "07:30"]',
            'days = ["fri", "mon"]',
            'brief = "x"',
        )
    )
    second = read(
        one_job(
            'id = "a"',
            'times = ["07:30", "09:00"]',
            'days = ["mon", "fri"]',
            'brief = "x"',
        )
    )
    assert first.jobs == second.jobs


CODING = JobLimits(
    max_steps=30,
    max_seconds=600,
    max_micro_dollars=1_000_000,
    coding=CodingJobLimits(
        repos=("shop",), max_steps=80, max_seconds=1_800, max_micro_dollars=3_000_000
    ),
)
CODE_JOB = JOB + 'code = "shop"\n'


def read_coding(text: str) -> JobsFile | Failure:
    return read_jobs_file(text.encode(), CODING)


def test_a_coding_job_reads_its_repository_and_base_and_keeps_them_in_its_json() -> (
    None
):
    found = read_coding(HEAD + CODE_JOB + 'base = "release/2.0"\n')
    assert not isinstance(found, Failure), found
    (job,) = found.jobs
    assert (job.code, job.base) == ("shop", "release/2.0")
    text = job_json(job, "UTC")
    assert '"base":"release/2.0","brief"' in text
    assert '"code":"shop"' in text
    assert job_from_json(text) == (job, "UTC")


def test_a_coding_job_with_no_base_keeps_a_null_base_in_its_json() -> None:
    found = read_coding(HEAD + CODE_JOB)
    assert not isinstance(found, Failure), found
    (job,) = found.jobs
    assert job.base is None
    text = job_json(job, "UTC")
    assert '"base":null' in text
    assert job_from_json(text) == (job, "UTC")


def test_a_job_that_does_not_code_has_the_text_it_had_before() -> None:
    (job,) = read(HEAD + JOB).jobs
    text = job_json(job, "UTC")
    assert (job.code, job.base) == (None, None)
    assert '"code"' not in text and '"base"' not in text
    assert job_from_json(text) == (job, "UTC")


def test_a_coding_job_s_budgets_default_to_and_are_bounded_by_code_s() -> None:
    found = read_coding(HEAD + CODE_JOB)
    assert not isinstance(found, Failure), found
    (job,) = found.jobs
    assert (job.max_steps, job.max_seconds, job.max_micro_dollars) == (
        80,
        1_800,
        3_000_000,
    )
    # Past the run settings' 30 steps, within [code]'s 80.
    within = read_coding(HEAD + CODE_JOB + "max_steps = 50\nmax_dollars = 2.5\n")
    assert not isinstance(within, Failure), within
    over = read_coding(HEAD + CODE_JOB + "max_steps = 81\n")
    assert isinstance(over, Failure)
    assert over.message == (
        'jobs.toml: job "morning-notes": max_steps must be a whole number from 1 to 80.'
    )
    # A job that does not code keeps the run settings' bounds.
    plain = read_coding(HEAD + JOB + "max_steps = 50\n")
    assert isinstance(plain, Failure)
    assert "from 1 to 30" in plain.message


@pytest.mark.parametrize(
    ("lines", "limits", "what"),
    [
        (CODE_JOB, LIMITS, "code needs a [code] table in the settings"),
        (
            JOB + 'code = "garden"\n',
            CODING,
            "code must be the name of a repository in [[code.repos]]",
        ),
        (
            JOB + "code = 3\n",
            CODING,
            "code must be the name of a repository in [[code.repos]]",
        ),
        (JOB + 'base = "main"\n', CODING, "base is only allowed with code"),
        (
            CODE_JOB + 'base = "two words"\n',
            CODING,
            "base must be a branch name git takes",
        ),
        (CODE_JOB + 'base = "-main"\n', CODING, "base must be a branch name git takes"),
        (CODE_JOB + 'check = "claims"\n', CODING, "a job with code may not have check"),
        (
            CODE_JOB + 'check = "notes-tidy"\n',
            CODING,
            "a job with code may not have check",
        ),
    ],
)
def test_each_wrong_repository_or_base_is_refused(
    lines: str, limits: JobLimits, what: str
) -> None:
    found = read_jobs_file((HEAD + lines).encode(), limits)
    assert isinstance(found, Failure), found
    assert found.message == f'jobs.toml: job "morning-notes": {what}.'


@pytest.mark.parametrize(
    ("named", "read_as"),
    [("mac", "terminal"), ("phone", "telegram"), ("terminal", "terminal")],
)
def test_a_place_reads_as_the_channel_the_ledger_keeps(
    named: str, read_as: str
) -> None:
    found = read(
        one_job('id = "a"', 'times = ["07:30"]', 'brief = "x"', f'channel = "{named}"')
    )
    assert found.jobs[0].channel == read_as


def test_a_private_job_to_the_mac_reads() -> None:
    found = read(
        one_job(
            'id = "a"',
            'times = ["07:30"]',
            'brief = "x"',
            'channel = "mac"',
            "private = true",
        )
    )
    assert found.jobs[0].private
    assert found.jobs[0].channel == "terminal"


def test_a_job_s_mode_and_telling_default_to_auto_and_always() -> None:
    job = read(one_job('id = "a"', 'times = ["07:30"]', 'brief = "x"')).jobs[0]
    assert (job.permission_mode, job.telling) == ("auto", "always")


def test_a_job_at_the_defaults_has_the_text_it_had_before_modes() -> None:
    # Written out, the defaults change nothing: every job in force today
    # keeps its hash, so no run is read as made after a change.
    bare = read(one_job('id = "a"', 'times = ["07:30"]', 'brief = "x"')).jobs[0]
    named = read(
        one_job(
            'id = "a"',
            'times = ["07:30"]',
            'brief = "x"',
            'permission_mode = "auto"',
            'channel = "phone"',
            'telling = "always"',
        )
    ).jobs[0]
    assert job_json(named, "UTC") == job_json(bare, "UTC")
    assert "permission_mode" not in job_json(bare, "UTC")
    assert "telling" not in job_json(bare, "UTC")


def test_a_job_s_own_mode_and_telling_are_in_its_text_and_read_back() -> None:
    job = read(
        one_job(
            'id = "a"',
            'times = ["07:30"]',
            'brief = "x"',
            'permission_mode = "read_only"',
            'telling = "news_or_problem"',
        )
    ).jobs[0]
    text = job_json(job, "UTC")
    assert json.loads(text)["permission_mode"] == "read_only"
    assert json.loads(text)["telling"] == "news_or_problem"
    assert job_from_json(text) == (job, "UTC")
    bare = read(one_job('id = "a"', 'times = ["07:30"]', 'brief = "x"')).jobs[0]
    assert job_hash(text) != job_hash(job_json(bare, "UTC"))


def test_a_job_s_chat_is_in_its_text_only_when_a_chat_set_it_up() -> None:
    lines = ('id = "a"', 'times = ["07:30"]', 'brief = "x"')
    bare = read(one_job(*lines)).jobs[0]
    from_chat = read(one_job(*lines, 'from_chat = "chat-1"')).jobs[0]
    assert (bare.from_chat, from_chat.from_chat) == (None, "chat-1")
    assert "from_chat" not in json.loads(job_json(bare, "UTC"))
    assert job_from_json(job_json(from_chat, "UTC")) == (from_chat, "UTC")


def test_a_job_s_skill_is_in_its_text_only_when_it_names_one() -> None:
    lines = ('id = "a"', 'times = ["07:30"]', 'brief = "x"')
    bare = read(one_job(*lines)).jobs[0]
    named = read(one_job(*lines, 'skill = "weekly-report"')).jobs[0]
    assert (bare.skill, named.skill) == (None, "weekly-report")
    assert "skill" not in json.loads(job_json(bare, "UTC"))
    assert job_from_json(job_json(named, "UTC")) == (named, "UTC")


def test_a_paused_job_keeps_when_it_was_paused_in_its_text() -> None:
    lines = ('id = "a"', 'times = ["07:30"]', 'brief = "x"', "enabled = false")
    by_hand = read(one_job(*lines)).jobs[0]
    paused = read(one_job(*lines, 'paused_at = "2026-12-17T07:30:00.000Z"')).jobs[0]
    assert (by_hand.paused_at, paused.paused_at) == (None, "2026-12-17T07:30:00.000Z")
    assert "paused_at" not in job_json(by_hand, "UTC")
    text = job_json(paused, "UTC")
    assert json.loads(text)["paused_at"] == "2026-12-17T07:30:00.000Z"
    assert job_from_json(text) == (paused, "UTC")


@pytest.fixture
def listings(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """Count each listing of the zone database, starting with none read."""
    counted: list[str] = []

    def listed() -> set[str]:
        counted.append("listed")
        return {"Pacific/Auckland", "UTC"}

    monkeypatch.setattr(jobs_file, "available_timezones", listed)
    jobs_file.zone_names.cache_clear()
    yield counted
    # The next test reads the real database again.
    jobs_file.zone_names.cache_clear()


def test_the_zone_database_is_listed_once_however_many_names_are_checked(
    listings: list[str],
) -> None:
    assert [is_zone(name) for name in ("UTC", "Pacific/Auckland", "Mars/Olympus")] == [
        True,
        True,
        False,
    ]
    assert is_zone("UTC")
    assert listings == ["listed"]
