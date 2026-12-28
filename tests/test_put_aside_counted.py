"""How a follow-up's first reply, which no model wrote, is counted and drawn."""

import pytest

from lamplighter.core.call_spans import tool_call_span
from lamplighter.core.put_aside import FOLLOW_UP
from lamplighter.core.run_spans import spans_of_run
from lamplighter.ports import Event
from tests.job_life_kit import ends, says
from tests.question_kit import asks, put
from tests.test_day_report import report
from tests.test_put_aside import Aside


@pytest.fixture
def events() -> tuple[Event, ...]:
    """Give a session whose job put a change aside, which you said yes to."""
    job = Aside()
    row = job.run(asks(put("milk", "one")), ends(), says("It waits."))
    job.follow(row)
    job.says_yes(row, says("Milk is noted."))
    return job.events(row)


def test_the_day_counts_only_the_replies_a_model_wrote(
    events: tuple[Event, ...],
) -> None:
    lines = report(list(events), events[0].at[:10])
    by_model = lines[lines.index("By model:") + 1 : lines.index("Errors by kind: none")]
    (named,) = by_model
    assert named.startswith("  made-up-1: 4 calls")


def test_the_follow_up_s_span_holds_its_call_and_one_model_call(
    events: tuple[Event, ...],
) -> None:
    (started,) = [e for e in events if e.payload.get("trigger") == FOLLOW_UP]
    spans = [
        each.span
        for each in spans_of_run([e for e in events if e.run_id == started.run_id])
    ]
    ended = next(span for span in spans if span.kind == "run")
    assert ended.name.endswith("venue")
    assert ended.attributes["lamp.run.steps"] == 1
    assert ended.attributes["lamp.run.tool_calls"] == 1
    assert [span.kind for span in spans].count("model") == 1
    (called,) = [span for span in spans if span.kind == "tool"]
    assert called.parent_id == ended.span_id
    assert "lamp.step" not in called.attributes
    assert "milk" in str(called.content)
    # A step of the run, opened in the traces, finds the same span.
    (reply,) = [e for e in events if e.payload.get("from_code") is True]
    run = [e for e in events if e.run_id == started.run_id]
    assert tool_call_span(run, reply.seq, 0) == called.span_id
