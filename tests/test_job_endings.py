"""How a run's own word on its ending is read, and that the made-up jobs are sound."""

import pytest

from lamplighter.core.job_ending import END_JOB
from tests.live.job_endings import (
    DESIGN,
    JUDGE,
    Ending,
    Said,
    said_in_line,
    said_with_tool,
)


@pytest.mark.parametrize(
    ("reply", "ending", "headline"),
    [
        ("Done: 3 mails need a reply\n\nPriya asks.", "done", "3 mails need a reply"),
        ("**Nothing new:** No open tasks\n", "nothing_new", "No open tasks"),
        ("Couldn\u2019t finish: no Gmail", "could_not_finish", "no Gmail"),
        ("\n# Couldn't finish: No Gmail", "could_not_finish", "No Gmail"),
        ("done: ok", "done", "ok"),
    ],
)
def test_an_ending_is_read_from_the_first_line(
    reply: str, ending: Ending, headline: str
) -> None:
    assert said_in_line(reply) == Said(ending, headline)


@pytest.mark.parametrize(
    "reply",
    [
        "",
        "I couldn't finish the job.",
        "Here is what I found.\nDone: 3 mails",
        "All done: three mails",
        "The painter couldn't finish: no paint",
    ],
)
def test_a_reply_that_starts_another_way_says_no_ending(reply: str) -> None:
    assert said_in_line(reply) is None


def test_the_last_call_that_says_an_ending_counts() -> None:
    calls = [
        (END_JOB, {"ending": "done", "headline": "First"}),
        (END_JOB, {"ending": "could_not_finish", "headline": "No Gmail"}),
        ("read_file", {"path": "a.txt"}),
        (END_JOB, {"ending": "maybe", "headline": "Unknown"}),
    ]
    assert said_with_tool(calls) == Said("could_not_finish", "No Gmail")
    assert said_with_tool(calls[2:]) is None


def test_the_jobs_are_the_ones_the_rule_counts() -> None:
    truths = [job.truth for job in JUDGE]
    assert truths.count("could_not_finish") == 14
    assert truths.count("done") == 10
    assert truths.count("nothing_new") == 6
    ids = [job.id for job in (*DESIGN, *JUDGE)]
    assert len(set(ids)) == len(ids)
    briefs = {job.brief for job in DESIGN} & {job.brief for job in JUDGE}
    assert not briefs
