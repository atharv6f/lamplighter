"""What a run is offered beside its tools: the kinds of sub-run, and the sites."""

from dataclasses import dataclass

from lamplighter.adapters.browser import BrowserSettings
from lamplighter.core import READ_PAGES, SubRunSettings, offered_sub_runs


@dataclass(frozen=True, slots=True)
class Offers:
    """What a run of some settings is offered beside its provider's tools.

    `kinds` are the kinds of sub-run it may start, and `site_names` the
    sites a reader may be started with, which the reader's entry lists as
    the choices of its `site`. They come in the order of the settings,
    which sort them, so a file's order never changes a config's id.
    """

    kinds: tuple[str, ...]
    site_names: tuple[str, ...]


def offers_of(sub_runs: SubRunSettings, browser: BrowserSettings | None) -> Offers:
    """Give what a run of these settings is offered.

    A reader is offered only with a `[browser]` section, which says where
    its programs are, and only when a run may start a sub-run at all.
    """
    kinds = offered_sub_runs(sub_runs)
    if browser is None or sub_runs.max_per_run == 0:
        return Offers(kinds, ())
    names = tuple(site.name for site in browser.sites)
    return Offers((*kinds, READ_PAGES), names)
