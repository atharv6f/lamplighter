"""What a probe reads back from its log: the last reply, and the recall calls run."""

from lamplighter.core import MODEL_RESPONSE, REPLY_READY, probe_answer
from lamplighter.ports import TextPart, ToolCallPart
from tests.run_history import History, reply_payload

RECALL = ToolCallPart(id="c1", name="recall", arguments={"query": "sister name"})
NO_QUERY = ToolCallPart(id="c2", name="recall", arguments=None, raw_arguments="{")
SHELL = ToolCallPart(id="c3", name="shell", arguments={"command": "true"})


def ready(history: History, text: str) -> None:
    payload = {"text": text, "kind": "answer", "run_reason": "done", "run_detail": None}
    history.add(REPLY_READY, payload)


def test_the_last_reply_is_read_and_each_recall_counted() -> None:
    history = History()
    calls = (RECALL, NO_QUERY, SHELL)
    history.add(MODEL_RESPONSE, reply_payload(calls, "tool_calls", None, None, None))
    ready(history, "First.")
    ready(history, "Maya.")
    answer = probe_answer(history.events)
    assert answer.reply == "Maya."
    assert answer.recall_calls == 2
    assert answer.queries == ("sister name",)


def test_a_reply_that_is_not_whole_runs_no_call_so_none_is_counted() -> None:
    history = History()
    # A refused reply is never acted on, whatever calls it holds.
    history.add(MODEL_RESPONSE, reply_payload((RECALL,), "refused", None, None, None))
    answer = probe_answer(history.events)
    assert (answer.reply, answer.recall_calls, answer.queries) == ("", 0, ())


def test_a_reply_with_text_only_has_no_recall() -> None:
    history = History()
    parts = (TextPart(text="UNKNOWN"),)
    history.add(MODEL_RESPONSE, reply_payload(parts, "end", None, None, None))
    ready(history, "UNKNOWN")
    assert probe_answer(history.events).recall_calls == 0
