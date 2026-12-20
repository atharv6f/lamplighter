"""The sentence a run's end is shown with, from the detail the harness saved."""

from collections.abc import Mapping

# The details the harness saves with a run's end, a short code each, and
# the sentence a client shows for it. A detail is the code of what ended
# the run; the notice it sent says more.
_WORDS: Mapping[str, str] = {
    "daily_cap": "Stopped at the day's cap. The cap is in Settings, under Usage.",
    "steps": "Stopped at its limit on steps.",
    "seconds": "Stopped at its limit on time.",
    "tokens": "Stopped at its limit on tokens.",
    "micro_dollars": "Stopped at its limit on money.",
    "shadow_budget": "Stopped: a rehearsal spends at most half of the day's cap.",
    "repeated_call": "Stopped: it called the same tool the same way again.",
    "config_reverted": "Stopped: its version was taken out of use while it ran.",
    "config_changed": "Stopped: the settings changed while it ran.",
    "compaction_failed": "Stopped: the chat could not be made short enough to go on.",
    "context_too_large": "Stopped: the chat is too long for the model.",
    "refused": "The model refused to answer.",
    "empty_reply": "The model gave an empty reply.",
    "reply_cut": "The model's reply was cut off.",
    "no_model": "No model could take the run.",
    "workspace": "This coding session cannot work in its copy.",
}
# A failed model call's detail: this, then the kind of failure.
_MODEL_FAILED = "model_"


def run_end_words(detail: str) -> str:
    """Give the sentence for a run's end detail.

    A detail this build has no sentence for, as one a newer harness saved,
    is given as it was saved, so the end still says something.
    """
    words = _WORDS.get(detail)
    if words is not None:
        return words
    if detail.startswith(_MODEL_FAILED):
        kind = detail.removeprefix(_MODEL_FAILED).replace("_", " ")
        return f"The model call failed: {kind}."
    return detail
