"""The parts of the acts on whole sessions, built from the running service."""

from pathlib import Path

from lamplighter.adapters.sqlite import (
    clear_after_delete,
    delete_refused,
    export_folder_name,
    export_for_request,
)
from lamplighter.app.link.manage_sessions import Exported, ManageSessionsParts
from lamplighter.app.link.own_parts import WireSources
from lamplighter.ports import AUDIT_FOLDER, Failure
from lamplighter.ports.owner_link import Refusal, refusal


def wire_manage_sessions(sources: WireSources) -> ManageSessionsParts | None:
    """Give the parts in the service, and none in the reader, which writes nothing."""
    service = sources.service
    if service is None:
        return None
    connection, clock = sources.stores.connection, sources.clock
    blobs = service.opened.stores.blobs
    audit = sources.folder / AUDIT_FOLDER

    async def export(session_id: str, folder: Path) -> Exported | Refusal | Failure:
        report = await export_for_request(connection, blobs, session_id, folder, clock)
        if isinstance(report, Failure):
            return _refused_or_failed(report)
        return Exported(Path(report.folder), report.events, report.files_sha256)

    def cleared(session_id: str) -> bool:
        after = clear_after_delete(connection, audit, session_id)
        # A log another process holds open is cleared at the next start.
        return after.packets_removed

    return ManageSessionsParts(
        export=export,
        folder_for=export_folder_name,
        delete_refused=lambda session_id: delete_refused(connection, session_id),
        clear_after_delete=cleared,
    )


def _refused_or_failed(failed: Failure) -> Refusal | Failure:
    # A row that names a file by its hash alone is the session's own state,
    # not a failed store: the export says which and writes nothing.
    if failed.kind == "needs_user":
        return refusal("bad_request", failed.message)
    return failed
