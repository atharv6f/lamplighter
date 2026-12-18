"""The two models a comparison measures: the one named, and the model in use.

The model in use is the first model on this Mac in the config's routes:
the one the private route uses. Both are sized to the bake-off rule's
window and longest reply, so both are asked the same requests, as every
candidate of the bake-off is.
"""

import dataclasses
from dataclasses import dataclass
from pathlib import Path

from lamplighter.app.config import Config
from lamplighter.app.model_settings import ModelEntry
from lamplighter.bench import BakeoffRule
from lamplighter.ports.owner_link import Refusal, refusal


@dataclass(frozen=True, slots=True)
class Pair:
    """The two models compared, as entries of the config in use.

    `config` is that config, built to run here. Both entries are sized to
    the rule's window and longest reply, so both are asked the same
    requests, as every candidate of the bake-off is.
    """

    config: Config
    tried: ModelEntry
    in_use: ModelEntry


def pair_of(config: Config, name: str, rule: BakeoffRule, home: Path) -> Pair | Refusal:
    """Give the model named and the model in use, sized to the rule, or why not.

    The model in use is the first model on this Mac in the config's routes.
    The tried one must be another entry on this Mac, at another address,
    with its weights in its `weights_dir`. Both must count a request's
    tokens and hold the rule's window.
    """
    tried = next((e for e in config.models if e.name == name), None)
    if tried is None:
        return refusal("no_such", f"No model of yours is named {name}.")
    in_use = in_use_of(config)
    if in_use is None:
        return refusal("no_local_model", "No model on this Mac is in use.")
    unfit = _unfit(tried, in_use, rule, home)
    if unfit is not None:
        return refusal("bad_request", unfit)
    return Pair(config, _sized(tried, rule), _sized(in_use, rule))


def in_use_of(config: Config) -> ModelEntry | None:
    """Give the first model on this Mac in the config's routes, or None."""
    entries = {entry.name: entry for entry in config.models}
    for route in config.routes:
        for name in route.models:
            entry = entries[name]
            if entry.local is not None and entry.profile.stays_on_mac:
                return entry
    return None


def _unfit(
    tried: ModelEntry,
    in_use: ModelEntry,
    rule: BakeoffRule,
    home: Path,
) -> str | None:
    local = tried.local
    if local is None or not tried.profile.stays_on_mac:
        return f"{tried.name} does not run on this Mac."
    if tried.name == in_use.name:
        return f"{tried.name} is the model in use."
    assert in_use.local is not None, "the model in use runs on this Mac"
    if local.base_url == in_use.local.base_url:
        return f"{tried.name} has the address of the model in use, {local.base_url}."
    for entry in (tried, in_use):
        assert entry.local is not None, "both run on this Mac"
        if entry.local.count != "llama_cpp":
            return (
                f"{entry.name} cannot count a request's tokens, so no request is"
                " known to fit."
            )
        if entry.profile.window < rule.capture_window:
            return (
                f"{entry.name} holds {entry.profile.window:,} tokens, less than the"
                f" rule's window of {rule.capture_window:,}."
            )
    if local.weights is None:
        return f"{tried.name} names no weights_from and weights_dir."
    if not weights_dir(tried, home).is_dir():
        return (
            f"The weights of {tried.name} are not fetched. Run"
            f" `lamplighter models fetch {tried.name}` first."
        )
    return None


def weights_dir(entry: ModelEntry, home: Path) -> Path:
    """Give the folder the entry's weights are kept in, with `~` as `home`."""
    assert entry.local is not None and entry.local.weights is not None, (
        "only an entry that names its weights has a folder for them"
    )
    return entry.local.weights.kept_in(home)


def _sized(entry: ModelEntry, rule: BakeoffRule) -> ModelEntry:
    # Every model of the bake-off is asked with the rule's window and
    # longest reply, so all are asked the same requests and all fit.
    profile = dataclasses.replace(
        entry.profile, window=rule.capture_window, max_output=rule.capture_max_tokens
    )
    return dataclasses.replace(entry, profile=profile)
