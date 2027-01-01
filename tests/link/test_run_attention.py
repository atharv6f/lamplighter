"""The attention list gives a run that failed, until you mark it seen."""

import dataclasses
from pathlib import Path

import pytest

from lamplighter.app.link import ATTENTION
from lamplighter.app.link.attention import attention_list
from lamplighter.app.link.attention_sessions import AttentionSessions
from lamplighter.app.link.own_parts import OwnParts
from lamplighter.app.link.sessions import ACTS
from lamplighter.ports import RUN_END, Failure
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from tests.link.chat_kit import CLIENT, ChatBench, chat_bench, run
from tests.link.feeds import save_made
from tests.link.made_events import SESSION, Log

FAILED: JsonObject = {"reason": "failed", "detail": "", "second_look": []}


@pytest.fixture
def bench(tmp_path: Path) -> ChatBench:
    made = chat_bench(tmp_path)
    log = Log()
    saved = (log.started(), log.run("run-1"), log.in_run(RUN_END, FAILED, "run-1"))
    run(save_made(made.log, *saved))
    return made


def _listed(bench: ChatBench) -> records.AttentionListReturns:
    context = dataclasses.replace(
        bench.context, attention=ATTENTION, own=OwnParts([AttentionSessions()])
    )
    found = run(attention_list(context, records.AttentionListParams()))
    assert isinstance(found, records.AttentionListReturns), found
    return found


def test_a_failed_run_needs_you_until_you_mark_it_seen(bench: ChatBench) -> None:
    before = _listed(bench)
    assert [(one.kind, one.session, one.run) for one in before.entries] == [
        ("failed_run", SESSION, "run-1")
    ]

    params = records.RunMarkSeenParams(runs=("run-1",), request_id="req-1")
    marked = run(bench.runner(ACTS).run("run.mark_seen", params, CLIENT))
    assert isinstance(marked, dict), marked

    after = _listed(bench)
    assert after.entries == ()
    assert after.rev != before.rev


def test_a_session_the_feed_holds_is_read_from_the_feed_s_fold(
    bench: ChatBench,
) -> None:
    feed = bench.context.feed
    stepped = run(feed.step())
    assert not isinstance(stepped, Failure), stepped
    params = records.RunMarkSeenParams(runs=("run-1",), request_id="req-1")
    run(bench.runner(ACTS).run("run.mark_seen", params, CLIENT))

    # Until the feed reads the mark, its fold says the run is not seen.
    held = _listed(bench)
    assert [(one.kind, one.run) for one in held.entries] == [("failed_run", "run-1")]
    stepped = run(feed.step())
    assert not isinstance(stepped, Failure), stepped
    assert _listed(bench).entries == ()
