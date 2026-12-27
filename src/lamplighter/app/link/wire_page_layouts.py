"""The wire of the pages the service waits for the app to lay out."""

from functools import partial

from lamplighter.app.link.own_parts import WireSources
from lamplighter.core.page_layouts import PageLayouts


def wire_page_layouts(sources: WireSources) -> PageLayouts | None:
    """Give the waits `app/main.py` built, told of the clients of this service.

    None in the reader, which has no service that could wait for a page.
    """
    waits, service = sources.built.find(PageLayouts), sources.service
    if waits is None or service is None:
        return None
    signals = service.opened.signals
    waits.connect(
        watched=lambda: signals.listeners > 0,
        changed=partial(signals.collections_changed, ("page_layouts",)),
    )
    return waits
