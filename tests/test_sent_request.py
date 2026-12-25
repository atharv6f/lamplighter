"""What a model was sent is built again from the log, in every form a plan sends."""

from lamplighter.core.context_plan import Compact, Send
from lamplighter.core.sent_request import SentRequest, ShownUnder, sent_request
from lamplighter.ports import Event, TextPart
from tests.planned import planned
from tests.run_history import CONTEXT, History
from tests.test_context_plan import FRONT, LIMIT, TOO_LARGE, answered, given, step

SHOWN = ShownUnder(FRONT, CONTEXT, LIMIT)


def _asked(history: History, kind: str, size: int, cut: int | None = None) -> Event:
    payload: dict[str, object] = {"deadline_ms": 1, "size_bytes": size}
    if cut is not None:
        payload["cut"] = cut
    return history.add(kind, payload)


def _summary_sent(history: History, window: int) -> None:
    # The plan's summary request, saved, is built again to the same messages.
    plan = planned(history.events, given(window=window))
    assert isinstance(plan, Compact), plan
    before = list(history.events)
    asked = _asked(history, "compaction_request", plan.request.size_bytes, cut=plan.cut)
    sent = sent_request(before, asked, SHOWN)
    assert isinstance(sent, SentRequest), sent
    assert sent.messages == plan.request.messages
    assert sent.front == plan.request.front


def test_a_step_s_request_is_built_again_as_the_plan_sent_it() -> None:
    history = History().start("Look.")
    for n in range(3):
        step(history, f"{n}" * 500)
    plan = planned(history.events, given())
    assert isinstance(plan, Send)
    before = list(history.events)
    asked = _asked(history, "model_request", plan.built.size_bytes)
    sent = sent_request(before, asked, SHOWN)
    assert isinstance(sent, SentRequest), sent
    assert sent.messages == plan.built.messages
    # Saved with another size, it is not given as what was sent.
    other = _asked(history, "model_request", plan.built.size_bytes + 1)
    assert sent_request(before, other, SHOWN) is None


def test_a_summary_sent_in_its_plain_form_is_built_again() -> None:
    # A refusal as too large forces a summary, which fits whole.
    history = History().start("Look.")
    for n in range(10):
        step(history, "Seen.", said=f"{n}" * 300)
    history.request()
    history.reply(error=TOO_LARGE)
    _summary_sent(history, 200_000)


def test_a_summary_sent_in_its_shorter_form_is_built_again() -> None:
    history = History().start("Look.")
    old_cut = step(history, "Seen.", said="First look.")
    history.summarized(old_cut, TextPart("Looked once."))
    answered(history)
    history.end()
    history.start("w" * 30_000, "m2", "run-2")
    answered(history)
    history.end()
    history.start("Go on.", "m3", "run-3")
    for _ in range(3):
        step(history, "r" * 500)
    _summary_sent(history, 12_000)


def test_a_summary_sent_in_its_shortest_form_is_built_again() -> None:
    history = History().start("Look.")
    for n in range(10):
        step(history, "Seen.", said=f"{n}" * 3_000)
    _summary_sent(history, 12_000)
