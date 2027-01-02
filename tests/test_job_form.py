"""The form you fill in, read as the job it makes."""

import dataclasses

import pytest

from lamplighter.core import form_job, new_job_id
from lamplighter.core.job_form import NOT_SHOWN_START
from lamplighter.ports import AtTimes, Every, ScheduledJob, SendLine, ToldLine, Until
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_records import JobForm
from scripts.made_up_jobs import jobs_in

FORM = JobForm(
    name="Notes",
    brief="Read my made-up notes.",
    times=("07:30",),
    reply_place="phone",
    mode="auto",
)


def job_of(table: str) -> ScheduledJob:
    return jobs_in(f'zone = "UTC"\n[[jobs]]\n{table}\n')[0]


def formed(form: JobForm, before: ScheduledJob | None = None) -> ScheduledJob:
    job_id = "notes" if before is None else before.id
    found = form_job(form, (job_id, before), "UTC")
    assert isinstance(found, ScheduledJob), found
    return found


@pytest.mark.parametrize(
    ("name", "taken", "found"),
    [
        ("Notes", set[str](), "notes"),
        ("  Morning   news!  ", set[str](), "morning-news"),
        ("Café menu", set[str](), "caf-menu"),
        ("2 a day", set[str](), "job-2-a-day"),
        ("Notes", {"notes"}, "notes-2"),
        ("Notes", {"notes", "notes-2"}, "notes-3"),
        ("a" * 50, set[str](), "a" * 40),
        ("a" * 50, {"a" * 40}, "a" * 38 + "-2"),
        ("ab-" + "c" * 40, {"ab-" + "c" * 37}, "ab-" + "c" * 35 + "-2"),
        ("!!", set[str](), None),
        ("", set[str](), None),
    ],
)
def test_a_new_id_comes_from_the_name_and_is_never_one_taken(
    name: str, taken: set[str], found: str | None
) -> None:
    assert new_job_id(name, taken) == found


def test_a_new_job_s_form_makes_the_job_it_says() -> None:
    assert formed(FORM) == job_of(
        'id = "notes"\ntimes = ["07:30"]\nbrief = "Read my made-up notes."'
    )


def test_every_field_of_the_form_reaches_its_key() -> None:
    form = JobForm(
        name="Notes",
        brief="B",
        times=("19:00", "07:30"),
        days=("mon", "fri"),
        reply_place="mac",
        catch_up_hours=0,
        wait_hours=3,
        limits=records.JobLimits(steps=5, seconds=60, cost=333_333),
        mode="read_only",
        telling="news_or_problem",
        skill="weekly-report",
        connector_tools=("mail__read",),
        first_look_addresses=("https://example.com/a",),
    )
    assert formed(form) == job_of(
        'id = "notes"\ntimes = ["19:00", "07:30"]\ndays = ["mon", "fri"]\n'
        'brief = "B"\nchannel = "mac"\ncatch_up_hours = 0\n'
        "wait_hours = 3\nmax_steps = 5\nmax_seconds = 60\nmax_dollars = 0.333333\n"
        'permission_mode = "read_only"\ntelling = "news_or_problem"\n'
        'skill = "weekly-report"\n'
        'connector_tools = ["mail__read"]\n'
        'wake_on_change = ["https://example.com/a"]'
    )


def test_a_change_keeps_the_chat_the_job_was_set_up_in() -> None:
    before = job_of('id = "notes"\ntimes = ["07:30"]\nbrief = "B"\nfrom_chat = "c-1"')
    assert formed(FORM, before).from_chat == "c-1"
    assert formed(FORM).from_chat is None


def test_the_form_leaves_the_page_the_job_keeps() -> None:
    before = job_of(
        'id = "notes"\ntimes = ["07:30"]\nbrief = "B"\nkeeps = "a-00000000000a"'
    )
    assert formed(FORM, before).keeps == "a-00000000000a"


def test_a_change_keeps_takes_away_or_replaces_the_skill() -> None:
    before = job_of(
        'id = "notes"\ntimes = ["07:30"]\nbrief = "B"\nskill = "weekly-report"'
    )
    kept = formed(dataclasses.replace(FORM, skill=None), before)
    none = formed(dataclasses.replace(FORM, skill=""), before)
    other = formed(dataclasses.replace(FORM, skill="short-news"), before)
    assert (kept.skill, none.skill, other.skill) == (
        "weekly-report",
        None,
        "short-news",
    )


def test_a_coding_job_names_its_repository_and_base() -> None:
    form = dataclasses.replace(FORM, repo="shop", base="dev")
    job = formed(form)
    assert (job.code, job.base) == ("shop", "dev")


def test_a_change_keeps_what_the_form_does_not_hold() -> None:
    before = job_of(
        'id = "notes"\nevery_minutes = 30\nbrief = "Old"\nenabled = false\n'
        'paused_at = "2026-12-17T09:00:00.000Z"\noutside = true\n'
        'check = "notes-ok"\ncatch_up_hours = 2\nwait_hours = 5'
    )
    form = JobForm(brief="New", reply_place="phone", mode="auto")
    job = formed(form, before)
    assert job == dataclasses.replace(before, told=(ToldLine("New"),), check="claims")


def test_a_change_keeps_the_places_to_send_to_until_the_words_or_the_tool_go() -> None:
    line = SendLine("chat__post", "C1", "#shop")
    before = dataclasses.replace(
        job_of(CHECKED), connector_tools=("chat__post", "mail__find"), sends=(line,)
    )
    form = dataclasses.replace(FORM, brief=before.told[0].text)
    assert formed(form, before).sends == (line,)
    kept = dataclasses.replace(form, connector_tools=("chat__post",))
    assert formed(kept, before).sends == (line,)
    gone = dataclasses.replace(form, connector_tools=("mail__find",))
    assert formed(gone, before).sends == ()
    other = dataclasses.replace(form, brief="Tell the shop my news.")
    assert formed(other, before).sends == ()
    skilled = dataclasses.replace(form, skill="weekly-report")
    assert formed(skilled, before).sends == ()


CHECKED = (
    'id = "notes"\ntimes = ["07:30"]\nbrief = "Read my made-up notes."\n'
    'check = "notes-ok"'
)


def test_a_change_that_leaves_the_words_alone_keeps_the_check() -> None:
    form = dataclasses.replace(FORM, times=("09:00",), connector_tools=("mail__read",))
    job = formed(form, job_of(CHECKED))
    assert job.check == "notes-ok"
    assert (job.starts, job.connector_tools) == (
        (AtTimes(("09:00",)),),
        ("mail__read",),
    )


@pytest.mark.parametrize("draft_check", [True, False])
def test_a_change_can_ask_for_a_new_check_or_none_with_the_words_as_they_are(
    draft_check: bool,
) -> None:
    before = job_of(CHECKED)
    job = formed(dataclasses.replace(FORM, draft_check=draft_check), before)
    assert job == dataclasses.replace(before, check="claims")


def test_a_job_that_starts_or_stops_coding_keeps_no_check() -> None:
    plain = job_of(CHECKED)
    coding = formed(dataclasses.replace(FORM, repo="shop"), plain)
    assert coding.check == "claims"


def test_a_change_with_a_new_schedule_takes_the_old_one_away() -> None:
    before = job_of('id = "notes"\ntimes = ["07:30"]\ndays = ["mon"]\nbrief = "B"')
    form = dataclasses.replace(FORM, times=None, every_minutes=15)
    job = formed(form, before)
    assert job.starts == (Every(15),)


def test_a_change_can_take_tools_and_a_first_look_away() -> None:
    before = job_of(
        'id = "notes"\ntimes = ["07:30"]\nbrief = "B"\nwake_test = "look"\n'
        'connector_tools = ["mail__read"]\ntelling = "news_or_problem"'
    )
    form = dataclasses.replace(
        FORM, connector_tools=(), first_look_addresses=(), telling="always"
    )
    job = formed(form, before)
    assert (job.connector_tools, job.wake_test, job.wake_on_change) == ((), None, None)
    assert job == dataclasses.replace(
        before,
        told=(ToldLine(FORM.brief),),
        connector_tools=(),
        wake_test=None,
        telling="always",
        check="claims",
    )


@pytest.mark.parametrize(
    ("changes", "words"),
    [
        ({"times": ("25:00",)}, "times must be"),
        ({"times": None}, "it needs one of"),
        ({"limits": records.JobLimits(steps=10_001, seconds=60, cost=1)}, "max_steps"),
        ({"brief": ""}, "what it is told must be"),
        ({"name": ""}, "name must be"),
        ({"until": records.JobUntil(date="tomorrow")}, "until"),
    ],
)
def test_a_form_that_makes_no_job_says_why_in_the_reader_s_words(
    changes: dict[str, object], words: str
) -> None:
    found = form_job(dataclasses.replace(FORM, **changes), ("notes", None), "UTC")
    assert isinstance(found, str) and found.startswith("The job can't be so: ")
    assert words in found, found


def test_the_same_words_sent_back_keep_the_lines_and_where_they_came_from() -> None:
    before = dataclasses.replace(
        job_of(CHECKED), told=(ToldLine("Read my", "c-1", 4), ToldLine("notes."))
    )
    same = formed(dataclasses.replace(FORM, brief="Read my\nnotes."), before)
    assert (same.told, same.check) == (before.told, "notes-ok")


def test_a_job_with_several_starts_keeps_them_unless_the_form_sets_one() -> None:
    several = dataclasses.replace(
        job_of(CHECKED), starts=(AtTimes(("07:30",)), Every(720))
    )
    left = dataclasses.replace(FORM, times=None)
    assert formed(left, several).starts == several.starts
    assert form_job(FORM, ("notes", several), "UTC") == NOT_SHOWN_START


def test_the_form_sets_and_takes_away_the_model_and_the_end() -> None:
    until = records.JobUntil(date="2027-01-31", words="when I take a job")
    job = formed(dataclasses.replace(FORM, model="main", until=until))
    assert (job.model, job.until) == (
        "main",
        Until("2027-01-31", "when I take a job"),
    )
    assert formed(FORM, job).until == job.until
    none = dataclasses.replace(FORM, model="", until=records.JobUntil())
    after = formed(none, job)
    assert (after.model, after.until) == (None, None)


def test_a_change_keeps_the_job_s_own_zone() -> None:
    before = dataclasses.replace(job_of(CHECKED), zone="Pacific/Auckland")
    assert formed(FORM, before).zone == "Pacific/Auckland"
