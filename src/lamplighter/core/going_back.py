"""Works out what putting an earlier version of an artifact back changes.

What a job keeps up to date has its newest rows from this morning, and going
back is about how it looks. So there only the layout goes back.
"""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

from lamplighter.core.page_rows import SHEET_SETTING, rows_in, sheet_named
from lamplighter.core.sheet import read_sheet
from lamplighter.ports import (
    ArtifactAt,
    ArtifactHead,
    ArtifactLibrary,
    ArtifactVersion,
    Failure,
    GoBack,
    GoBackLayout,
    SavedVersion,
    ScheduledJob,
)

type PutBack = Callable[[str, GoBack | GoBackLayout], Awaitable[SavedVersion | Failure]]


@dataclass(frozen=True, slots=True)
class WentBack:
    """What going back saved, and whether it left the rows as they were.

    `changed` is False when the artifact said all of that already.
    """

    saved: SavedVersion
    changed: bool
    rows_stay: bool


async def go_back(
    library: ArtifactLibrary,
    jobs: Sequence[ScheduledJob],
    head: ArtifactHead,
    to: int,
    read_at: int,
    put_back: PutBack,
) -> WentBack | Failure:
    """Put version `to` of an artifact back, with what its sheet needs for it.

    `put_back` saves one such edit of an artifact, each time under the same id
    of the change, so all of this can run again after a kill.
    """
    stays = await rows_stay(library, jobs, head)
    own = await _has_own_rows(library, head)
    if isinstance(stays, Failure):
        return stays
    if isinstance(own, Failure):
        return own
    # A page changed since you looked is refused, so its sheet is left alone.
    sheet = stays and not own and head.version == read_at
    went = await _sheet_went_back(library, head, to, put_back) if sheet else False
    if isinstance(went, Failure):
        return went
    only_layout = stays and own
    edit = GoBackLayout(to, read_at) if only_layout else GoBack(to, read_at)
    saved = await put_back(head.artifact_id, edit)
    if isinstance(saved, Failure):
        return saved
    changed = went or bool(saved.parts) or saved.look
    return WentBack(saved, changed, rows_stay=stays)


async def rows_stay(
    library: ArtifactLibrary, jobs: Sequence[ScheduledJob], head: ArtifactHead
) -> bool | Failure:
    """Say whether going back leaves the rows as they are now.

    A page's rows are in a sheet, which may be a tab beside it. A sheet's stay when
    a job keeps the sheet up to date, or a page that shows it.
    """
    at = await library.get(head.artifact_id)
    if isinstance(at, Failure):
        return at
    named = None if at is None else rows_in(at)
    if at is None or named is None:
        return False
    if named != head.artifact_id or sheet_named(at.parts) == named:
        return True
    kept = {job.keeps for job in jobs if job.keeps is not None}
    if not kept:
        return False
    if head.artifact_id in kept:
        return True
    pages = await library.with_setting(SHEET_SETTING, head.artifact_id, kept_here=True)
    if isinstance(pages, Failure):
        return pages
    return any(page.artifact_id in kept for page in pages)


async def _has_own_rows(library: ArtifactLibrary, head: ArtifactHead) -> bool | Failure:
    at = await library.get(head.artifact_id)
    if isinstance(at, Failure):
        return at
    return at is not None and rows_in(at) == head.artifact_id


def layouts_only(versions: Sequence[ArtifactVersion]) -> tuple[ArtifactVersion, ...]:
    """Leave out the versions that changed only rows, but for the newest one."""
    return tuple(
        version
        for version in versions
        if version.layout or version.titled or version is versions[0]
    )


async def _sheet_went_back(
    library: ArtifactLibrary, page: ArtifactHead, to: int, put_back: PutBack
) -> bool | Failure:
    """Put the layout of a page's sheet back, if version `to` needs it.

    The page's script asks for columns by their names, so it would stand empty
    if one of them has another name now. The layout is then again what it was
    when that version of the page was saved. Says whether it had to be.
    """
    then = await library.get_at(page.artifact_id, to)
    if isinstance(then, Failure):
        return then
    # Of a version that isn't there the store says so.
    sheet_id = None if then is None else sheet_named(then.parts)
    if sheet_id is None or sheet_id == page.artifact_id:
        return False
    now = await library.get(sheet_id)
    before = await _as_it_was_for(library, page.artifact_id, to, sheet_id)
    if isinstance(now, Failure):
        return now
    if isinstance(before, Failure):
        return before
    if now is None or before is None or _names(before) <= _names(now):
        return False
    saved = await put_back(sheet_id, GoBackLayout(before.version, now.version))
    return saved if isinstance(saved, Failure) else True


async def _as_it_was_for(
    library: ArtifactLibrary, page_id: str, version: int, sheet_id: str
) -> ArtifactAt | None | Failure:
    pages = await library.versions(page_id)
    sheets = await library.versions(sheet_id)
    if isinstance(pages, Failure):
        return pages
    if isinstance(sheets, Failure):
        return sheets
    saved_at = next(each.at for each in pages if each.version == version)
    # Newest first. The times are all written alike, so they compare as text.
    before = next((each.version for each in sheets if each.at <= saved_at), None)
    return None if before is None else await library.get_at(sheet_id, before)


def _names(sheet: ArtifactAt) -> set[tuple[str, str]]:
    return {
        (table.name, column.name)
        for table in read_sheet(sheet.parts)
        for column in table.columns
    }
