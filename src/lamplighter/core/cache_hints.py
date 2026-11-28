"""Where a request marks the points the provider may store everything before. Pure."""

from lamplighter.ports import CacheHint


def hints_for(
    most_hints: int, system_count: int, message_count: int
) -> tuple[CacheHint, ...]:
    """Give the hints of a request, by how many the model's profile allows.

    With one, the last message. With two, the last system text too, which
    keeps the front stored when the history changes. With three or more,
    the third message from the end as well: in the common case that is
    where the request before this one ended, so the provider has a second
    place to find what it stored then. A hint whose system text or message
    does not exist is left out.
    """
    wanted: list[CacheHint] = []
    if most_hints >= 2 and system_count > 0:
        wanted.append(CacheHint("system", system_count - 1))
    if most_hints >= 3 and message_count >= 3:
        wanted.append(CacheHint("message", message_count - 3))
    if most_hints >= 1 and message_count > 0:
        wanted.append(CacheHint("message", message_count - 1))
    return tuple(wanted)
