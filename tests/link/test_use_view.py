"""The read `usage.view` through the link: its days, its names and what it refuses."""

import asyncio
from pathlib import Path

from lamplighter.adapters import CountingIds
from lamplighter.adapters.in_memory import InMemoryJobLedger, InMemoryRolloutLedger
from lamplighter.adapters.sqlite import (
    SqliteChangeStore,
    SqliteFolderStore,
    SqliteJobStore,
    SqliteLinkStore,
)
from lamplighter.app.link.folders import FolderParts
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.app.link.use_view import usage_view
from lamplighter.app.owner import Owner
from lamplighter.ports import owner_records as records
from tests.link.settings_kit import settings_parts
from tests.link.version_kit import VersionLink, refused, version_link, version_stores
from tests.run_history import SESSION, History
from tests.schedule_kit import NO_REPOS
from tests.settings_text import GOOD, with_local
from tests.sqlite.helpers import opened
from tests.watch_kit import NoFindings


def link_of(folder: Path, settings: str = GOOD, zone: str = "UTC") -> VersionLink:
    """Give a link in `zone` with the parts of jobs and folders, which hold nothing."""
    connection = opened(folder / "things.db")
    jobs = JobsParts(
        InMemoryJobLedger(),
        SqliteJobStore(connection),
        folder,
        NO_REPOS,
        InMemoryRolloutLedger(),
        SqliteChangeStore(connection),
        NoFindings(),
    )
    folders = FolderParts(
        SqliteFolderStore(connection), SqliteLinkStore(connection), CountingIds("f")
    )
    stores = version_stores(folder, settings)
    return version_link(
        folder,
        stores=stores,
        settings=settings_parts(owner=Owner(zone=zone)),
        more=[jobs, folders],
    )


def view(
    link: VersionLink,
    first: str | None = None,
    last: str | None = None,
    keep: tuple[records.UseKey, ...] | None = None,
) -> object:
    params = records.UsageViewParams(first=first, last=last, keep=keep)
    return asyncio.run(usage_view(link.context, params))


def test_the_page_shows_the_last_week_when_no_days_are_named(tmp_path: Path) -> None:
    link = link_of(tmp_path)
    link.draft_put_in_use()
    history = History().start("Which tea is best?")
    history.add("model_request", {"deadline_ms": 600_000, "model_name": "frontier"})
    history.add("model_response", {"cost_micro_dollars": 1_500})
    link.saved(history.events)
    found = view(link)
    assert isinstance(found, records.UsageViewReturns), found
    assert (found.first, found.last, found.today) == (
        "2026-11-20",
        "2026-11-26",
        "2026-11-26",
    )
    assert found.total.cost == 1_500
    (chat,) = found.things
    assert chat.key == records.UseKey(kind="chat", id=SESSION)
    assert chat.name is not None and chat.name.text == "Which tea is best?"
    earlier = view(link, last="2026-11-25")
    assert isinstance(earlier, records.UsageViewReturns)
    assert (earlier.first, earlier.total.cost) == ("2026-11-19", 0)


def test_the_days_are_those_of_the_clock_you_are_shown(tmp_path: Path) -> None:
    found = view(link_of(tmp_path, zone="Pacific/Honolulu"))
    assert isinstance(found, records.UsageViewReturns), found
    assert found.today == "2026-11-25"


def test_only_what_is_kept_is_counted(tmp_path: Path) -> None:
    link = link_of(tmp_path)
    history = History().start()
    for model, cost in (("frontier", 1_500), ("other", 20)):
        history.add("model_request", {"deadline_ms": 600_000, "model_name": model})
        history.add("model_response", {"cost_micro_dollars": cost})
    link.saved(history.events)
    found = view(link, keep=(records.UseKey(kind="model", id="other"),))
    assert isinstance(found, records.UsageViewReturns), found
    assert found.total.cost == 20


def test_days_that_are_no_days_are_refused(tmp_path: Path) -> None:
    link = link_of(tmp_path)
    for first, last in (
        ("yesterday", None),
        (None, "0001-01-03"),
        ("2026-11-27", None),
        ("2026-11-09", "2026-11-08"),
    ):
        refused(view(link, first, last), "bad_request")


def test_a_call_to_a_model_on_this_mac_is_not_said_to_have_no_price(
    tmp_path: Path,
) -> None:
    link = link_of(tmp_path, with_local())
    history = History().start()
    for model in ("local", "frontier"):
        history.add("model_request", {"deadline_ms": 600_000, "model_name": model})
        history.add("model_response", {"cost_micro_dollars": None})
    link.saved(history.events)
    # No version is in use yet, so the draft says which models are here.
    found = view(link)
    assert isinstance(found, records.UsageViewReturns), found
    assert found.total.unpriced_calls == 1
