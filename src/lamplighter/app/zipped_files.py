"""Puts several files of one kind into a zip, each under a name of its own."""

import io
import zipfile
from collections.abc import Sequence

from lamplighter.app.link.artifact_files import Zipped, file_name


def zipped(titles: Sequence[str], files: Sequence[bytes], ending: str) -> Zipped:
    """Give the zip of the files, each named by its title."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as packed:
        for name, data in zip(_names_apart(titles, ending), files, strict=True):
            # With no time of its own each has the same one, so a file that is
            # asked for in pieces has the same bytes each time.
            entry = zipfile.ZipInfo(name)
            packed.writestr(entry, data, zipfile.ZIP_DEFLATED)
    return Zipped(out.getvalue())


def _names_apart(titles: Sequence[str], ending: str) -> list[str]:
    """Give each file a name, with a number behind one that is used."""
    used: set[str] = set()
    names: list[str] = []
    for title in titles:
        name, count = file_name(title, ending), 1
        # A Mac takes two names for one file when only their capitals differ.
        while name.casefold() in used:
            count += 1
            name = file_name(title, f" {count}{ending}")
        used.add(name.casefold())
        names.append(name)
    return names
