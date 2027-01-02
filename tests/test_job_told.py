"""What a job was told since its brief: one line more, one line less, and the brief."""

import json
from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest

from lamplighter.app.job_changing import (
    CHECK_TAKEN_OFF,
    LINE_TOO_LONG,
    NOTHING_NEW,
    JobChanges,
)
from lamplighter.app.job_lookup import LOOK_AT_JOBS, JobLookup
from lamplighter.core.job_told import (
    IS_THE_BRIEF,
    NO_SUCH_LINE,
    NOTHING_SINCE,
    with_brief,
    with_line,
    without_line,
)
from lamplighter.ports import (
    CLAIMS,
    Plan,
    ScheduledJob,
    SendLine,
    ToldLine,
    ToolResult,
    own_change_of,
)
from tests.job_tools_kit import JobsBench
from tests.sqlite.helpers import run
from tests.test_job_changing import changed, planned

BRIEF = ToldLine("Say which mail is new.", "chat-1", 1)
NO_ADS = ToldLine("Leave out adverts.", "chat-1", 4)
SHORT = ToldLine("Keep it to three lines.", "chat-2", 2)
TOLD = (BRIEF, NO_ADS, SHORT)


def test_a_new_brief_keeps_the_lines_that_are_still_at_its_end() -> None:
    text = "Say which mail is urgent.\nKeep it to three lines."
    new = ToldLine(text, "chat-9", 7)
    assert with_brief(TOLD, new) == (
        ToldLine("Say which mail is urgent.", "chat-9", 7),
        SHORT,
    )


def test_a_brief_that_only_loses_a_line_is_the_same_brief() -> None:
    new = ToldLine(f"{BRIEF.text}\n{NO_ADS.text}", "chat-9", 7)
    assert with_brief(TOLD, new) == (BRIEF, NO_ADS)


def test_a_brief_with_other_words_is_one_line() -> None:
    new = ToldLine("Count the ducks.\nSay how many.")
    assert with_brief(TOLD, new) == (new,)
    # A line of its own words is no line said since.
    assert with_brief(TOLD, SHORT) == (SHORT,)


def test_a_line_is_added_once_and_on_one_line() -> None:
    told = with_line(TOLD, ToldLine("Skip\n  the weather. ", "chat-3", 1))
    assert told == (*TOLD, ToldLine("Skip the weather.", "chat-3", 1))
    assert with_line(told, ToldLine("skip the weather")) == told


@pytest.mark.parametrize("words", ["Leave out adverts.", "leave  out Adverts"])
def test_a_line_is_found_by_its_words(words: str) -> None:
    assert without_line(TOLD, words) == (BRIEF, SHORT)


def test_a_line_that_is_not_there_is_said_with_those_that_are() -> None:
    assert without_line(TOLD, "Skip the weather.") == NO_SUCH_LINE.format(
        lines="Leave out adverts. / Keep it to three lines."
    )
    assert without_line(TOLD, BRIEF.text) == IS_THE_BRIEF
    assert without_line((BRIEF,), "Skip the weather.") == NOTHING_SINCE


def told(job: ScheduledJob) -> list[str]:
    return [line.text for line in job.told]


def test_a_thing_that_holds_from_now_on_goes_beside_the_brief(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    tool, before = JobChanges(bench.parts()), told(bench.job("morning-mail"))
    said = changed(tool, "morning-mail", from_now_on=NO_ADS.text, message=4)
    assert "From now on it is told: Leave out adverts." in said
    assert told(bench.job("morning-mail")) == [*before, NO_ADS.text]
    assert bench.job("morning-mail").told[-1] == NO_ADS
    assert planned(tool, "morning-mail", from_now_on="leave out adverts") == NOTHING_NEW
    said = changed(tool, "morning-mail", no_longer=NO_ADS.text)
    assert "It is told no longer: Leave out adverts." in said
    assert told(bench.job("morning-mail")) == before


def test_a_line_that_is_too_long_is_turned_back_and_never_cut(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    tool = JobChanges(bench.parts())
    before = bench.job("morning-mail")
    assert planned(tool, "morning-mail", from_now_on="x" * 401) == LINE_TOO_LONG
    assert bench.job("morning-mail") == before
    # A limit in the schema would cut the line while a local model writes it.
    schema = JobChanges(bench.parts()).list_tools()[0].spec.arguments_schema
    fields = cast(dict[str, object], schema["properties"])
    written = [fields[name] for name in ("from_now_on", "page_parts")]
    assert "maxLength" not in json.dumps(written)


def test_one_thing_can_take_the_place_of_another(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    tool, before = JobChanges(bench.parts()), told(bench.job("morning-mail"))
    changed(tool, "morning-mail", from_now_on="Keep it to three lines.")
    changed(
        tool,
        "morning-mail",
        no_longer="Keep it to three lines.",
        from_now_on="Keep it to five lines.",
    )
    assert told(bench.job("morning-mail")) == [*before, "Keep it to five lines."]


def test_what_it_is_told_can_be_undone_and_asks_nothing(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    plan = planned(JobChanges(bench.parts()), "morning-mail", from_now_on="Be brief.")
    assert isinstance(plan, Plan) and plan.undo is not None
    assert own_change_of(plan.undo) is not None


def test_a_thing_told_beside_the_brief_leaves_where_the_job_sends(
    tmp_path: Path,
) -> None:
    bench = JobsBench(tmp_path)
    mail = bench.job("morning-mail")
    club = SendLine(mail.connector_tools[0], "club", "Club")
    bench.save(replace(mail, sends=(club,)))
    tool = JobChanges(bench.parts())
    plan = planned(tool, "morning-mail", from_now_on="Be brief.")
    assert isinstance(plan, Plan) and plan.undo is not None
    changed(tool, "morning-mail", from_now_on="Be brief.")
    assert bench.job("morning-mail").sends == (club,)
    changed(tool, "morning-mail", brief="Count the ducks.")
    assert bench.job("morning-mail").sends == ()


def test_new_words_beside_the_brief_take_its_check_off_and_mark_it(
    tmp_path: Path,
) -> None:
    bench = JobsBench(tmp_path)
    bench.save(replace(bench.job("morning-mail"), check="three-lines"))
    tool = JobChanges(bench.parts())
    said = changed(tool, "morning-mail", from_now_on="Be brief.", outside=True)
    assert CHECK_TAKEN_OFF in said
    assert bench.job("morning-mail").check == CLAIMS
    assert bench.job("morning-mail").outside


def test_the_setup_says_what_it_was_told_since(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    changed(JobChanges(bench.parts()), "morning-mail", from_now_on="Be brief.")
    found = run(
        JobLookup(bench.parts()).call(
            LOOK_AT_JOBS, {"show": "setup", "job": "morning-mail"}
        )
    )
    assert isinstance(found, ToolResult)
    assert found.text.endswith(
        "What the person told it since, a line for each:\n   - Be brief."
    )
