"""The wire that gives a rehearsal you ask for its parts."""

from lamplighter.app.link.job_rehearsing import JobRehearsing
from lamplighter.app.link.own_parts import WireSources


def wire_job_rehearsing(sources: WireSources) -> JobRehearsing | None:
    """Give a rehearsal's parts, in the service only, as the reader runs nothing."""
    service = sources.service
    if service is None:
        return None
    return JobRehearsing(
        caps=service.caps,
        local_models=service.job_parts.local_models,
        skills=service.job_parts.skills,
        profiles=service.job_parts.profiles,
        wake=service.wake_lanes,
        stop=service.running.ask_stop,
    )
