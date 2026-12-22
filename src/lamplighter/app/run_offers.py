"""What a run is offered that depends on its settings, beside the usual tools."""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.adapters.browser import BrowserSettings
from lamplighter.app.model_settings import ModelEntry
from lamplighter.core import READ_PAGES, SubRunSettings, offered_sub_runs


@dataclass(frozen=True, slots=True)
class Offers:
    """What a run of some settings is offered beside the tools every run has.

    `kinds` are the kinds of sub-run it may start, and `site_names` the
    sites a reader may be started with, which the reader's entry lists as
    the choices of its `site`. They come in the order of the settings,
    which sort them, so a file's order never changes a config's id.
    `sees_images` says whether it may look closer at an image.
    """

    kinds: tuple[str, ...]
    site_names: tuple[str, ...]
    sees_images: bool


def any_sees(models: Sequence[ModelEntry]) -> bool:
    """Say whether any of the settings' models can see images.

    A run may move between them, and its tools stay the same all along.
    """
    return any(entry.profile.images for entry in models)


def offers_of(
    sub_runs: SubRunSettings,
    browser: BrowserSettings | None,
    models: Sequence[ModelEntry],
) -> Offers:
    """Give what a run of these settings is offered.

    A reader is offered only with a `[browser]` section, which says where
    its programs are, and only when a run may start a sub-run at all.
    """
    kinds, sees = offered_sub_runs(sub_runs), any_sees(models)
    if browser is None or sub_runs.max_per_run == 0:
        return Offers(kinds, (), sees)
    names = tuple(site.name for site in browser.sites)
    return Offers((*kinds, READ_PAGES), names, sees)
