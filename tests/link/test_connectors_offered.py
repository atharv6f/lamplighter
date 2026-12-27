"""The accounts a list offers, and what each needs as your sign-ins stand."""

from pathlib import Path

import pytest

from lamplighter.app.connector_file import add_mapping
from lamplighter.app.connector_offers import FILES
from lamplighter.app.link.connectors import connector_list
from lamplighter.ports.owner_records import (
    ConnectorListParams,
    ConnectorListReturns,
    OfferedConnector,
)
from tests.link.act_kit import run
from tests.link.test_connectors import Bench, made_bench


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return made_bench(tmp_path)


def offered(bench: Bench) -> dict[str, OfferedConnector]:
    found = run(connector_list(bench.link.context, ConnectorListParams()))
    assert isinstance(found, ConnectorListReturns) and found.offered is not None
    return {each.server: each for each in found.offered}


def add(bench: Bench, server: str, text: str | None = None) -> None:
    shipped = (FILES / f"{server}.toml").read_text() if text is None else text
    add_mapping(str(bench.review.own), server, shipped.encode())


def test_each_account_is_offered_with_what_it_needs_first(bench: Bench) -> None:
    found = offered(bench)
    assert {name: (each.needs, each.added) for name, each in found.items()} == {
        "gmail": ("client_id_and_secret", False),
        "calendar": ("client_id_and_secret", False),
        "notion": ("nothing", False),
        "slack": ("client_id", False),
        "github": ("token", False),
    }
    assert [len(each.steps) for each in found.values()] == [3, 3, 1, 3, 3]


def test_a_google_sign_in_leaves_the_other_nothing_to_set_up(bench: Bench) -> None:
    add(bench, "gmail")
    assert offered(bench)["calendar"].needs == "client_id_and_secret"
    bench.broker.ends["gmail"] = None
    bench.parts.sign_ins.forget("gmail")
    found = offered(bench)
    assert (found["gmail"].added, found["calendar"].added) == (True, False)
    assert found["gmail"].needs == found["calendar"].needs == "nothing"
    # What is left to say has no page to open.
    assert [step.page for step in found["calendar"].steps] == [None]
    assert found["slack"].needs == "client_id"


def test_a_file_of_yours_that_does_not_read_is_there_all_the_same(
    bench: Bench,
) -> None:
    add(bench, "github", "v = 2\n")
    github = offered(bench)["github"]
    assert (github.added, github.needs) == (True, "token")


def test_a_file_you_changed_says_what_it_needs(bench: Bench) -> None:
    text = (FILES / "calendar.toml").read_text()
    assert "client_secret = true" in text
    add(
        bench, "calendar", text.replace("client_secret = true", "client_secret = false")
    )
    calendar = offered(bench)["calendar"]
    assert calendar.needs == "client_id"
    # No page made for the shipped file is given for a changed one.
    assert [step.page for step in calendar.steps] == [None, None]


def test_a_file_you_changed_to_need_nothing_has_the_sign_in_too(bench: Bench) -> None:
    # Any file whose service registers an app by itself will do. Its tools
    # are in the set of its app's name.
    text = (FILES / "notion.toml").read_text()
    text = text.replace('service = "notion"', 'service = "github"')
    add(bench, "github", text.replace('name = "notion"', 'name = "github"'))
    github = offered(bench)["github"]
    assert (github.needs, len(github.steps)) == ("nothing", 1)
