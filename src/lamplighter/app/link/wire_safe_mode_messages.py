"""The parts of taking a message back and leaving safe mode, from the service."""

from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.link.safe_mode_messages import SafeModeParts
from lamplighter.app.safe_mode import clear_starts


def wire_safe_mode_messages(sources: WireSources) -> SafeModeParts | None:
    """Give the parts in the service, and none in the reader, which writes nothing."""
    service = sources.service
    if service is None:
        return None
    folder = sources.folder
    return SafeModeParts(
        running=service.running.is_running,
        safe=service.safe,
        clear_starts=lambda: clear_starts(folder),
        end=service.end_safe_mode,
    )
