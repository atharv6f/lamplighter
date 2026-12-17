"""The wire of the version in use: where your draft and the stored configs are kept.

The capabilities `configs`, `rules`, `skills`, `models`, `usage` and
`privacy` all read the version in use and your draft, and the acts of
each put your draft in use. They share this one part.
"""

from pathlib import Path

from lamplighter.app.draft_in_use import VersionStores
from lamplighter.app.folder_writes import writes_done_file
from lamplighter.app.link.own_parts import WireSources


def wire_version(sources: WireSources) -> VersionStores | None:
    """Give where the version in use is kept, from the running service.

    The stores of configs and rows are the service's own. The reader has
    none, so it serves none of these calls.
    """
    service = sources.service
    if service is None:
        return None
    return VersionStores(
        settings=sources.settings_file,
        own_dir=Path(sources.config.context.own_dir),
        writes_done=writes_done_file(sources.config.store.dir),
        configs=service.parts.configs,
        rollout=service.parts.rollout,
        ids=service.parts.ids,
        clock=sources.clock,
        revision=sources.code_revision,
    )
