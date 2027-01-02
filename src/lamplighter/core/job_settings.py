"""Whether your settings hold what a job names: its repository and its model. Pure.

A job is asked about when it is saved, and again at each start, since you
may take a repository or a model out of the settings meanwhile.
"""

from collections.abc import Mapping

from lamplighter.ports import ModelProfile, ScheduledJob

# The names of the repositories a job may code in, or None when the settings
# have no `[code]`, and then no job may name one.
type CodeRepos = tuple[str, ...] | None


def repo_problem(job: ScheduledJob, repos: CodeRepos) -> str | None:
    """Say why the job can't code in the repository it names, or None."""
    if job.code is None or job.code in (repos or ()):
        return None
    if repos is None:
        return f"it codes in {job.code}, and your settings have no [code] table"
    return f"it codes in {job.code}, which is not in your settings' repositories"


def model_problem(
    job: ScheduledJob, profiles: Mapping[str, ModelProfile]
) -> str | None:
    """Say why the job can't run on the model it names, or None.

    A run calls tools, and a kept job's stays on this Mac.
    """
    if job.model is None:
        return None
    profile = profiles.get(job.model)
    if profile is None:
        return f"its model {job.model} is not in your settings"
    if not profile.tool_calls:
        return f"its model {job.model} cannot call tools"
    if job.kept_here and not profile.stays_on_mac:
        return f"it is kept on this Mac, and its model {job.model} is elsewhere"
    return None
