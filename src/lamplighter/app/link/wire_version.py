"""The wire of the version in use: where your draft and the stored configs are kept.

The capabilities `configs`, `rules`, `skills`, `models`, `usage` and
`privacy` all read the version in use and your draft, and the acts of
each put your draft in use. They share this one part, which the reader
has too, so their reads answer while the service is stopped.
"""

from dataclasses import replace
from pathlib import Path

from lamplighter.app.draft_in_use import VersionStores
from lamplighter.app.folder_writes import writes_done_file
from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.link.wire_improvement import LoopBuilt
from lamplighter.ports import IdSource


def wire_version(sources: WireSources) -> VersionStores | None:
    """Give where the version in use is kept, in the service and in the reader.

    The reader reads the version as it is saved. Reading it in the service
    first does the writes a promotion still owes your folder, and the
    reader writes nothing. The reader's ids are the loop's, which only a
    write would use. It has none where `app/main.py` built no loop.
    """
    service = sources.service
    if service is not None:
        return _stores(sources, service.parts.ids)
    loop = sources.built.find(LoopBuilt)
    if loop is None:
        return None
    return replace(_stores(sources, loop.ids), finishes_owed=False)


def _stores(sources: WireSources, ids: IdSource) -> VersionStores:
    return VersionStores(
        settings=sources.settings_file,
        own_dir=Path(sources.config.context.own_dir),
        writes_done=writes_done_file(sources.config.store.dir),
        configs=sources.configs,
        rollout=sources.rollout,
        ids=ids,
        clock=sources.clock,
        revision=sources.code_revision,
    )
