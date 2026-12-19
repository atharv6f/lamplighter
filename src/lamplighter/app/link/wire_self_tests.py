"""The wire of the capability `self_tests`: where the tests are, and their runs."""

from dataclasses import dataclass
from pathlib import Path

from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.self_test_runs import (
    SelfTestRuns,
    TrialStore,
    installed_trial_store,
)


@dataclass(frozen=True)
class SelfTestPlace:
    """The clone the process runs from, the Python that runs its tests, and the home.

    `app/main.py` gives it, as only it knows where the process runs from.
    """

    clone: Path
    python: Path
    home: Path


@dataclass(frozen=True)
class SelfTestParts:
    """The folder of the contract tests, and the runs, which only the service has.

    `contract` is None, and so every point counts no test, where no place
    was given, as in a test's service. `runs` is None in the reader and
    there: the runs are then refused.
    """

    contract: Path | None = None
    runs: SelfTestRuns | None = None


def wire_self_tests(sources: WireSources) -> SelfTestParts:
    """Give the self tests' parts: the runs in the service alone."""
    place = sources.built.find(SelfTestPlace)
    if place is None:
        return SelfTestParts()
    contract = place.clone / "tests" / "contract"
    if sources.service is None:
        return SelfTestParts(contract)
    runs = SelfTestRuns(
        place.clone, place.python, _trial(sources, place), sources.clock
    )
    return SelfTestParts(contract, runs)


def _trial(sources: WireSources, place: SelfTestPlace) -> TrialStore:
    # The trial copy runs its tests in its own store. Your service looks
    # for the trial copy's at each run, as it may be set up at any time.
    if sources.config.service.instance == "trial":
        folder = sources.folder
        return lambda: folder
    return lambda: installed_trial_store(place.home)
