"""The list of workspaces as `lamplighter code list` and `/workspaces` show it."""

from collections.abc import Mapping, Sequence

from lamplighter.ports import WorkspaceInfo

NO_WORKSPACES = "No workspaces."
# Before the service has read which runs hold the copies, a list with no
# holder could be wrong, so none is given.
HOLDERS_UNKNOWN = (
    "The workspaces are not listed until the service has read which runs"
    " hold them, which it does not do in safe mode."
)
HEADER = "workspace  repo  state  base  tip  created  tainted  kept here  held by"
# A commit is shown by its first characters, as git shows a short id.
_SHORT = 12
_NONE = "-"


def workspaces_text(infos: Sequence[WorkspaceInfo], holders: Mapping[str, str]) -> str:
    """Give one line for each workspace under a header, or say there are none.

    `holders` gives, by workspace id, the session whose open run holds it.
    A copy no create finished has no record, so it shows only its id and
    its state.
    """
    if not infos:
        return NO_WORKSPACES
    return "\n".join((HEADER, *(_line(info, holders) for info in infos)))


def _line(info: WorkspaceInfo, holders: Mapping[str, str]) -> str:
    fields = (
        info.workspace_id,
        info.repo or _NONE,
        info.state,
        _short(info.base),
        _short(info.branch_tip),
        info.created_at or _NONE,
        _yes_no(info.tainted),
        _yes_no(info.kept_here),
        holders.get(info.workspace_id, _NONE),
    )
    return "  ".join(fields)


def _short(commit: str | None) -> str:
    return _NONE if commit is None else commit[:_SHORT]


def _yes_no(mark: bool) -> str:
    return "yes" if mark else "no"
