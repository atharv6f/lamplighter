"""Made-up job sessions as the share reads them: their config, verdict and cost."""

import dataclasses

from lamplighter.ports import CheckOutcome, Event, JsonValue, TextPart
from tests.run_history import History

CHECK = "c" * 64


def job_log(
    config: str,
    outcome: CheckOutcome = "pass",
    check: str = CHECK,
    cost: int = 100,
    wall: bool = False,
    session: str = "sess-a",
) -> History:
    """Give a job's session whose one run, on `config`, was judged `outcome`."""
    history = History(session)
    history.start(portable_config_id=config)
    started = next(i for i, e in enumerate(history.events) if e.type == "run_started")
    history.events[started] = _with(history.events[started], trigger="job")
    history.request()
    history.reply(TextPart(text="Done."))
    history.events[-1] = _with(history.events[-1], cost_micro_dollars=cost)
    if wall:
        history.add(
            "tool_result",
            {
                "call_id": "c1",
                "text": "Refused.",
                "is_error": True,
                "decision": "deny",
                "rule_id": "protected_path",
            },
        )
    verdict = history.checked()
    history.events[-1] = _with(verdict, outcome=outcome, check_hash=check)
    history.end("done", "")
    return history


def _with(event: Event, **fields: JsonValue) -> Event:
    return dataclasses.replace(event, payload={**event.payload, **fields})
