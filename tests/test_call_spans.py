"""The span of one call of a run: the ones the run's own spans hold."""

from lamplighter.core import (
    NO_SUCH_CALL,
    model_call_span,
    spans_of_run,
    tool_call_span,
)
from lamplighter.ports import Event, TextPart
from tests.span_kit import MadeUpLog, MadeUpRun, tool_call


def _ids(run: MadeUpRun, kind: str) -> list[str]:
    spans = [made.span for made in spans_of_run(run.events)]
    return [span.span_id for span in spans if span.kind == kind]


def test_a_summary_call_is_counted_among_the_model_calls() -> None:
    run = MadeUpLog().run()
    run.start()
    run.summary(1)
    run.answered()
    run.end()

    found = [model_call_span(run.events, number) for number in (1, 2)]
    assert found == _ids(run, "model")
    assert model_call_span(run.events, 3) is NO_SUCH_CALL


def test_two_calls_of_one_reply_with_one_id_each_have_their_own_span() -> None:
    run = MadeUpLog().run()
    run.start()
    first, second = tool_call("c1", "note", n=1), tool_call("c1", "note", n=2)
    run.request()
    reply = run.reply(first, second, reason="tool_calls")
    run.ran(first)

    assert tool_call_span(run.events, reply.seq, 0) == _ids(run, "tool")[0]
    # The second has no result yet, and the first's is not taken for it.
    assert tool_call_span(run.events, reply.seq, 1) is None

    run.ran(second)
    found = [tool_call_span(run.events, reply.seq, place) for place in (0, 1)]
    assert found == _ids(run, "tool")


def test_a_call_id_used_again_in_a_later_step_names_that_step_s_call() -> None:
    run = MadeUpLog().run()
    run.start()
    call = tool_call("c1", "note")
    replies: list[Event] = []
    for _ in range(2):
        run.request()
        replies.append(run.reply(call, reason="tool_calls"))
        run.ran(call)
    run.request()
    run.reply(TextPart(text="All done."))

    found = [tool_call_span(run.events, reply.seq, 0) for reply in replies]
    assert found == _ids(run, "tool")
