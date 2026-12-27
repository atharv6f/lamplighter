"""The parts of the acts on whole sessions, built from the running service."""

from functools import partial
from pathlib import Path

from lamplighter.adapters.sqlite import (
    delete_refused,
    export_folder_name,
    export_for_request,
    remove_packets,
)
from lamplighter.app.link.manage_sessions import Exported, ManageSessionsParts
from lamplighter.app.link.own_parts import WireSources
from lamplighter.ports import AUDIT_FOLDER, Failure


def wire_manage_sessions(sources: WireSources) -> ManageSessionsParts | None:
    """Give the parts in the service, and none in the reader, which writes nothing."""
    service = sources.service
    if service is None:
        return None
    connection, clock = sources.stores.connection, sources.clock
    blobs = service.opened.stores.blobs
    audit = sources.folder / AUDIT_FOLDER

    async def export(session_id: str, folder: Path) -> Exported | Failure:
        report = await export_for_request(connection, blobs, session_id, folder, clock)
        if isinstance(report, Failure):
            return report
        return Exported(Path(report.folder), report.events)

    return ManageSessionsParts(
        export=export,
        folder_for=export_folder_name,
        delete_refused=lambda session_id, unshown: delete_refused(
            connection, session_id, unshown
        ),
        remove_packets=partial(remove_packets, audit),
    )
