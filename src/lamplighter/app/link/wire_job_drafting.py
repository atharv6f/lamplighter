"""The wire that gives a job's draft its models, the day's caps and a check's try."""

from functools import partial

from lamplighter.app.active_config import active_config
from lamplighter.app.link.checks_parts import CheckRunning
from lamplighter.app.link.job_drafting import JobDrafting
from lamplighter.app.link.own_parts import WireSources


def wire_job_drafting(sources: WireSources) -> JobDrafting | None:
    """Give a draft's parts, in the service only, as the reader starts no work.

    None also where `app/main.py` built no check's try, as a test's link
    may not.
    """
    service, running = sources.service, sources.built.find(CheckRunning)
    if service is None or running is None:
        return None
    parts = service.parts
    settings = service.settings
    return JobDrafting(
        config=partial(active_config, parts.rollout, parts.configs, parts.place),
        models=parts.models,
        caps=service.caps,
        save=partial(service.opened.acts.save, None),
        running=running,
        ids=parts.ids,
        code_revision=sources.code_revision,
        zone=lambda: settings.get().zone,
    )
