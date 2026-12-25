"""The parts of the acts on whole sessions, built from the running service."""

from pathlib import Path

from lamplighter.adapters.sqlite import (
    clear_after_delete,
    delete_refused,
    export_folder_name,
    export_for_request,
)
from lamplighter.app.file_sweep import FileSweep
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
    sweep = sources.built.find(FileSweep)

    async def export(session_id: str, folder: Path) -> Exported | Refusal | Failure:
        report = await export_for_request(connection, blobs, session_id, folder, clock)
        if isinstance(report, Failure):
            return _refused_or_failed(report)
        return Exported(Path(report.folder), report.events, report.files_sha256)

    def cleared(session_id: str) -> bool:
        after = clear_after_delete(connection, audit, session_id)
        # A log another process holds open is cleared at the next start.
        return after.packets_removed

    def files_left(folder: Path) -> None:
        # The export holds each file of the session under its hash. You may
        # have moved it before a repeat: the day's sweep takes them then.
        files = folder / "blobs"
        if sweep is not None and files.is_dir():
            sweep.chat_deleted({file.name for file in files.iterdir()})

    return ManageSessionsParts(
        export=export,
        folder_for=export_folder_name,
        delete_refused=lambda session_id, unshown: delete_refused(
            connection, session_id, unshown
        ),
        clear_after_delete=cleared,
        files_left=files_left,
    )


def _refused_or_failed(failed: Failure) -> Refusal | Failure:
    # A row that names a file by its hash alone is the session's own state,
    # not a failed store: the export says which and writes nothing.
    if failed.kind == "needs_user":
        return refusal("bad_request", failed.message)
    return failed
