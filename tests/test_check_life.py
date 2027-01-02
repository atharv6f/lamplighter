"""A check from new email to its chat, with the service's own parts."""

import dataclasses
import re
from pathlib import Path

import pytest

from lamplighter.app.chat import Connectors
from lamplighter.core.job_runs import job_of
from lamplighter.core.look_ending import END_LOOK, NOTED
from lamplighter.ports import Failure, JobPut, Until, job_hash, job_json
from tests.check_chat_kit import run, says
from tests.check_life_kit import (
    DONE,
    FETCH,
    READ,
    READ_ON,
    SEND,
    CheckLife,
    ends_look,
    found,
    looks,
)
from tests.memory_kit import YOU
from tests.sqlite.helpers import AT
from tests.watch_kit import ANYONE


@pytest.fixture
def life(tmp_path: Path) -> CheckLife:
    return CheckLife(tmp_path)


def failed(life: CheckLife) -> None:
    life.look(says("I looked."), says("I looked."))


def test_new_email_starts_a_look_and_what_it_finds_is_told_in_the_chat(
    life: CheckLife,
) -> None:
    life.mail_came("m1")
    row = life.look(looks((READ, {})), ends_look(found()), DONE)

    assert (row.state, row.reason) == ("ok", None)
    assert life.replies[1:] == ["**Rosa sent the lease.** It is attached."]
    assert life.sent == life.replies, "nothing of the look itself is sent"
    assert life.rehearsed == 0


def test_a_quiet_look_reaches_nobody(life: CheckLife) -> None:
    life.mail_came("m1")
    row = life.look(ends_look(), says("Nothing about the lease came, only an ad."))
    assert row.state == "ok"
    assert life.sent == ["I will."]


def test_a_look_has_only_reads_of_its_account_and_no_web(life: CheckLife) -> None:
    life.mail_came("m1")
    life.look(looks((SEND, {}), (FETCH, {})), ends_look(), DONE)
    assert [tool.name for tool in life.asked[-1].tools] == [END_LOOK, READ, READ_ON]
    assert life.called == []


def test_a_look_is_asked_once_for_its_ending_and_fails_without_it(
    life: CheckLife,
) -> None:
    life.mail_came("m1")
    row = life.look(says("I looked."), says("I looked."))
    assert (row.state, row.reason) == ("failed", "look:unsaid")
    assert life.sent == ["I will."]


def test_a_look_that_gives_a_topic_it_has_not_is_told_so(life: CheckLife) -> None:
    life.mail_came("m1")
    life.look(ends_look(found(topic=2)), ends_look(found()), DONE)
    results = [
        str(event.payload["text"])
        for event in life.of_look(life.rows[0])
        if event.type == "tool_result"
    ]
    assert results == ["topic must be the number of a topic, from 1 to 1.", NOTED]
    assert len(life.replies) == 2


def test_a_look_is_told_what_you_know_and_what_you_wrote(life: CheckLife) -> None:
    life.later(minutes=1)
    life.mail_came("m1")
    life.look(ends_look(found()), DONE)
    assert "Already told" not in life.brief().split("[")[-1]
    life.later(minutes=1)
    life.write("I signed it.", says("Good."))
    life.later(minutes=1)
    life.mail_came("m2")
    life.look(ends_look(), DONE)

    brief = life.brief()
    assert re.search(
        r"Already told, newest first:.*Rosa sent the lease: It is", brief, re.S
    )
    assert 'they wrote: "I signed it."' in brief
    assert "Tell me about the lease." not in brief, "that was before the check"


def test_the_email_of_a_failed_look_is_looked_at_again(life: CheckLife) -> None:
    life.mail_came("m1")
    failed(life)
    assert len(life.rows) == 1
    life.later(minutes=5)
    life.tick()

    assert [row.mail[0].ids for row in life.rows] == [("m1",), ("m1",)]
    life.look(ends_look(found()), DONE)
    assert len(life.replies) == 2
    life.later(hours=7)
    life.tick()
    assert len(life.rows) == 2, "a good look owes nothing"


def test_new_email_brings_what_a_failed_look_owes(life: CheckLife) -> None:
    life.mail_came("m1")
    failed(life)
    life.mail_came("m2")
    assert life.rows[0].mail[0].ids == ("m1", "m2")


def test_two_failed_looks_in_a_row_are_told_once(life: CheckLife) -> None:
    life.mail_came("m1")
    failed(life)
    assert life.sent == ["I will."]
    for hours in (1, 2, 7):
        life.later(hours=hours)
        life.tick()
        failed(life)
    assert len(life.rows) == 4
    (told,) = life.replies[1:]
    assert told.startswith("**I couldn't look, twice in a row.** I couldn't read email")

    life.later(hours=16)
    life.tick()
    life.look(ends_look(), DONE)
    life.mail_came("m9")
    failed(life)
    life.later(hours=1)
    life.tick()
    failed(life)
    assert len(life.replies) == 3, "after a good look it says so again"


def test_a_look_that_cannot_start_is_no_notice(life: CheckLife) -> None:
    life.connectors = Connectors()
    life.mail_came("m1")
    assert (life.rows[0].state, life.rows[0].reason) == ("refused", "connector_missing")
    assert life.sent == ["I will."]


def test_a_kill_before_a_look_is_settled_keeps_its_finding_once(
    life: CheckLife,
) -> None:
    life.mail_came("m1")

    async def dies(*_: object) -> Failure:
        raise _Killed

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(life.ledger, "move", dies)
        with pytest.raises(_Killed):
            life.look(ends_look(found()), DONE)
    assert life.rows[0].state == "running"
    life.tick()
    assert life.rows[0].state == "ok"
    life.tick()
    assert len(life.replies) == 2


class _Killed(Exception):
    """The service died here."""


def test_a_wide_check_s_findings_have_no_topic(tmp_path: Path) -> None:
    life = CheckLife(tmp_path, ANYONE)
    life.mail_came("m1")
    life.look(ends_look(found(topic=0)), DONE)
    newest = run(life.findings.of_job("the-lease", 1))
    assert not isinstance(newest, Failure)
    assert newest[0].finding.topic is None
    assert newest[0].counted


def test_where_it_stands_says_when_its_end_has_come(life: CheckLife) -> None:
    until = Until(None, "the lease is signed")
    check = dataclasses.replace(life.check, until=until)
    put = JobPut(check, job_hash(job_json(life.check)), YOU)
    assert run(life.jobs.put(put, AT)) is None

    def over() -> str | None:
        saved = run(life.jobs.all())
        assert not isinstance(saved, Failure) and saved[0].standing is not None
        return saved[0].standing.over

    life.mail_came("m1")
    life.look(ends_look(over=True), DONE)
    assert over() == "the lease is signed"
    life.mail_came("m2")
    life.look(ends_look(over=False), DONE)
    assert over() is None


def test_a_look_that_starts_on_this_mac_keeps_its_check_here(life: CheckLife) -> None:
    life.here = True
    life.mail_came("m1")
    assert job_of(life.rows[0]).kept_here
    saved = run(life.jobs.all())
    assert not isinstance(saved, Failure)
    assert [each.job.kept_here for each in saved] == [True]
