"""The tools a chat has on the jobs that are set up already, built together."""

from lamplighter.app.job_changing import JobChanges
from lamplighter.app.job_lookup import JobLookup
from lamplighter.app.job_offering import JobOffer
from lamplighter.app.job_starting import JobStarts
from lamplighter.app.job_tools_parts import JobToolsParts
from lamplighter.ports import ToolProvider


def tools_on_jobs(parts: JobToolsParts) -> tuple[ToolProvider, ...]:
    """Give the tools that look up, change and run the jobs this chat may see."""
    return (JobLookup(parts), JobChanges(parts), JobOffer(parts), JobStarts(parts))
