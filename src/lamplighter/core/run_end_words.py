"""Says in plain words why a run ended early, for a check that never ran.

A run's end saves its reason and a detail as codes, such as `failed` and
`no_model`. The sentence you read under the reply says them as words.
"""

from lamplighter.core.asking import ASKED
from lamplighter.core.next_move import CALLS_REFUSED, REPEATED_CALL
from lamplighter.core.put_aside import NEWER_RUN, YOUR_MESSAGE
from lamplighter.core.run_view import RunReason
from lamplighter.core.shadow_report import SHADOW_BUDGET

# Why a run ended, by the detail its end saved. A model's own failure is
# saved as `model_<kind>`, and is read by that word alone.
_BY_DETAIL = {
    "steps": "it took as many steps as one run may",
    "seconds": "it ran as long as one run may",
    "tokens": "it read and wrote as much as one run may",
    "micro_dollars": "it cost as much as one run may",
    "daily_cap": "the day's cap on use was reached",
    SHADOW_BUDGET: "the trial's budget was used up",
    "no_model": "no model could answer",
    "no_key": "its model has no API key",
    "context_too_large": "what it must keep whole no longer fits what a model reads",
    "compaction_failed": "summing up its older parts failed",
    "refused": "the model would not answer",
    "empty_reply": "the model's answer was empty",
    "reply_cut": "the model's answers kept being cut off at their length",
    REPEATED_CALL: "the model kept making the same call",
    CALLS_REFUSED: "one of its tools kept refusing the model's calls",
    "config_changed": "the settings in use changed while it ran",
    "config_reverted": "the settings in use were put back while it ran",
    ASKED: "it asked you something",
    YOUR_MESSAGE: "your message came first",
    NEWER_RUN: "a newer run of the job asks about the same",
    # A coding run whose copy of the repository cannot be had.
    "workspace": "its copy of the repository could not be had",
}

_MODEL_FAILED = "model_"

# Why, when the detail is one this table does not name. A run that ends
# done has its check's verdict, or a detail in the table when it asked you.
_BY_REASON: dict[RunReason, str] = {
    "limit": "it reached a limit",
    "cancelled": "you stopped it",
    "failed": "it failed",
}


def why_it_ended(reason: RunReason, detail: str) -> str:
    """Give why a run ended, as words that follow "the run ended because"."""
    if detail.startswith(_MODEL_FAILED):
        return "the model did not answer"
    return _BY_DETAIL.get(detail) or _BY_REASON[reason]
