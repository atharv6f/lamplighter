"""The tools a chat has on the jobs that are set up already, built together."""

from collections.abc import Callable

from lamplighter.app.check_changing import CheckChanges
from lamplighter.app.check_setting_up import CheckSetups
from lamplighter.app.job_changing import JobChanges
from lamplighter.app.job_lookup import JobLookup
from lamplighter.app.job_offering import JobOffer
from lamplighter.app.job_starting import JobStarts
from lamplighter.app.job_tools_parts import JobToolsParts
from lamplighter.ports import ToolProvider


def tools_on_jobs(
    parts: JobToolsParts, zone: Callable[[], str | None]
) -> tuple[ToolProvider, ...]:
    """Give the tools that look up, change and run the jobs this chat may see.

    Those that set up and change a check of the chat are among them. `zone` gives the
    zone a new check's times are read in, or None.
    """
    return (
        JobLookup(parts),
        JobChanges(parts),
        JobOffer(parts),
        JobStarts(parts),
        CheckSetups(parts, zone),
        CheckChanges(parts),
    )
