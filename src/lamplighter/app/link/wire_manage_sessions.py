"""The parts of the acts on whole sessions, built from the running service."""

from pathlib import Path

from lamplighter.adapters.sqlite import export_folder_name, export_for_request
from lamplighter.app.link.manage_sessions import Exported, ManageSessionsParts
from lamplighter.app.link.own_parts import WireSources
from lamplighter.ports import Failure
from lamplighter.ports.owner_link import Refusal, refusal


def wire_manage_sessions(sources: WireSources) -> ManageSessionsParts | None:
    """Give the parts in the service, and none in the reader, which writes nothing."""
    service = sources.service
    if service is None:
        return None
    connection, clock = sources.stores.connection, sources.clock
    blobs = service.opened.stores.blobs

    async def export(session_id: str, folder: Path) -> Exported | Refusal | Failure:
        report = await export_for_request(connection, blobs, session_id, folder, clock)
        if isinstance(report, Failure):
            return _refused_or_failed(report)
        return Exported(Path(report.folder), report.events)

    return ManageSessionsParts(export=export, folder_for=export_folder_name)


def _refused_or_failed(failed: Failure) -> Refusal | Failure:
    # A row that names a file by its hash alone is the session's own state,
    # not a failed store: the export says which and writes nothing.
    if failed.kind == "needs_user":
        return refusal("bad_request", failed.message)
    return failed
