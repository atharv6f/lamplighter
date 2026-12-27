"""The names of the time zones, spelled as the zone database has them."""

import functools
from zoneinfo import available_timezones


def is_zone(value: object) -> bool:
    """Say whether a value is a time zone's name, spelled as the zone database has it.

    `localtime` is never a zone's name: it is whatever the Mac is set to.
    Nor is a name the database keeps apart from its zones, such as one
    under `posix/` or `right/`, though `zoneinfo` can open its file.
    """
    if not isinstance(value, str) or value == "localtime":
        return False
    # The names are read from the database's folders, and not checked by
    # opening the zone's file: a Mac's disk ignores case, so the file of
    # "pacific/chatham" opens there, and a name saved so fails on a disk
    # that keeps case apart.
    return value in zone_names()


@functools.cache
def zone_names() -> frozenset[str]:
    """Give every zone's name in the zone database, read once for the process.

    Listing the database opens each of its files, which takes tens of
    milliseconds on a Mac, and the status reads your zone at every call.
    The database changes only with a macOS or Python update, which needs
    a restart anyway.
    """
    return frozenset(available_timezones())
