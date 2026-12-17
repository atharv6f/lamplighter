"""An edit of the settings file by an act on the version in use, where it was read.

Rules and routes are lists of tables in the settings file, and an edit
finds an entry by its place. So the list is read again just before the
edit, and when it is not the list the plan was made from, a hand edit came
in between and nothing is written.
"""

import asyncio
import tomllib
from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path
from typing import cast

from lamplighter.adapters import replace_flushed
from lamplighter.ports import Failure, JsonObject
from lamplighter.ports.owner_link import Refusal, refusal

type Edit = Callable[[str], str | Failure]


def settings_edit(
    settings: Path,
    where: tuple[str, ...],
    read: Sequence[JsonObject],
    edit: Edit,
) -> Callable[[], Awaitable[Refusal | Failure | None]]:
    """Give the write that edits the list at `where`, if it still holds `read`.

    `where` is the list's keys from the top of the file, such as
    `("policy", "rules")`. The file is read, changed and replaced whole.
    """

    async def write() -> Refusal | Failure | None:
        return await asyncio.to_thread(_write, settings, where, read, edit)

    return write


def _write(
    path: Path, where: tuple[str, ...], read: Sequence[JsonObject], edit: Edit
) -> Refusal | Failure | None:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        return _drive_failure(error)
    named = ".".join(where)
    if _file_list(text, where) != list(read):
        return _changed(
            f"Your {named} in the settings file changed since they were read."
        )
    changed = edit(text)
    if isinstance(changed, Failure):
        return _changed(f"Your settings file could not be changed: {changed.message}")
    try:
        replace_flushed(path, changed.encode("utf-8"))
    except OSError as error:
        return _drive_failure(error)
    return None


def _file_list(text: str, where: tuple[str, ...]) -> list[object] | None:
    # The list as the file holds it now, or None for a file that does not
    # read as TOML with that list. A list the file leaves out is empty.
    try:
        found: object = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return None
    for key in where:
        if not isinstance(found, dict):
            return None
        found = cast(dict[str, object], found).get(key, [])
    return cast(list[object], found) if isinstance(found, list) else None


def _drive_failure(error: OSError) -> Failure:
    return Failure(
        kind="unavailable",
        effect="unknown",
        message=f"The settings file could not be written: {error.strerror}.",
        source="settings",
    )


def _changed(why: str) -> Refusal:
    return refusal("changed_since_shown", f"{why} Look again.")
