"""The wire that gives a job's draft its models, the day's caps and a check's try."""

from functools import partial

from lamplighter.app.active_config import active_config
from lamplighter.app.chat import listed
from lamplighter.app.config import Config, with_servers
from lamplighter.app.link.checks_parts import CheckRunning
from lamplighter.app.link.job_drafting import JobDrafting
from lamplighter.app.link.own_parts import WireSources
from lamplighter.ports import Failure, ToolEntry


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

    async def config_now() -> Config | Failure:
        # A model you added since the service started is in the settings file
        # and not in the place it started with.
        place = with_servers(parts.place, parts.servers_now())
        try:
            return await active_config(parts.rollout, parts.configs, place)
        except ValueError as error:
            return _cannot_run(str(error))

    async def tools_now(config: Config) -> tuple[ToolEntry, ...] | Failure:
        try:
            tools = await service.tools_in_use()
            if tools is None:
                return _cannot_run("it was taken out of use")
            if isinstance(tools, Failure):
                return tools
            return tuple(listed(tools, config).values())
        except ValueError as error:
            return _cannot_run(str(error))

    return JobDrafting(
        config=config_now,
        models=parts.models,
        caps=service.caps,
        save=partial(service.opened.acts.save, None),
        running=running,
        tools=tools_now,
        ids=parts.ids,
        code_revision=sources.code_revision,
        zone=lambda: settings.get().zone,
    )


def _cannot_run(why: str) -> Failure:
    # A value, not a raise: it stops this draft, not the service.
    return Failure(
        kind="invalid_input",
        effect="none",
        message=f"The config in use cannot run here: {why}",
        source="config",
    )
