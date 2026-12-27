"""The line a search hit shows for a time a job was due and did not run."""

from lamplighter.core.link.marked_text import marked
from lamplighter.ports import owner_records as records

# Why a time did not run, after "did not run:", by the reason the ledger
# saved. The first four are the tick's skips, then the wake test's skip,
# then the refusals: those before a job starts, one while it waited for a
# sign-in, and the two its run's end
# turns into a refusal.
_WHY = {
    "collapsed": "several times came due together, and only the newest ran",
    "overlap": "the run before it was still going",
    "too_late": "the service came back after its catch-up time",
    "you": "you skipped it",
    "nothing_new": "its wake test found nothing new",
    "check_missing": "its check could not be read",
    "skill_missing": "the skill it works by was not in use",
    "repo_missing": "the repository it codes in was not in the settings",
    "model_missing": "the model it runs on was not one it could use",
    "called_off": "you paused, ended or removed it while it waited",
    "no_config": "no config was in use",
    "local_model_down": "the local model was not answering",
    "connector_missing": "a connector it names was not offered",
    "connector_held_back": "a connector it names was held back",
    "sign_in_needed": "a connector it names needed you to sign in again",
    "workspace": "its copy of the code could not be made",
    "daily_cap": "the day's spending cap was reached",
}


def missed_line(job_id: str, reason: str | None) -> records.MarkedText:
    """Give the job's name and why its time did not run, in the harness's words.

    A reason this list does not know, such as one a newer version saved,
    is left out rather than shown as a code.
    """
    why = _WHY.get(reason or "")
    text = f"{job_id} did not run" + ("." if why is None else f": {why}.")
    return marked(text, "harness")
