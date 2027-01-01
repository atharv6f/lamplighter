"""The accounts a list offers, and what each needs as your sign-ins stand."""

from pathlib import Path

import pytest

from lamplighter.app.connector_file import add_mapping, mapping_path
from lamplighter.app.connector_offers import FILES
from lamplighter.app.link.connectors import connector_list
from lamplighter.ports import SignedInAs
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
    return {each.service: each for each in found.offered}


def add(bench: Bench, server: str, text: str | None = None) -> None:
    shipped = (FILES / f"{server}.toml").read_text() if text is None else text
    add_mapping(str(bench.review.own), server, shipped.encode())


def test_each_account_is_offered_with_what_it_needs_first(bench: Bench) -> None:
    found = offered(bench)
    assert {name: (each.needs, each.keys_of) for name, each in found.items()} == {
        "gmail": ("client_id_and_secret", ()),
        "calendar": ("client_id_and_secret", ()),
        "drive": ("client_id_and_secret", ()),
        "notion": ("nothing", ()),
        "slack": ("client_id", ()),
        "github": ("token", ()),
    }
    assert [len(each.steps) for each in found.values()] == [3, 3, 3, 1, 3, 3]
    # With a key given before there is only the sign-in, and a token is typed anew.
    assert [len(each.again) for each in found.values()] == [1, 1, 1, 1, 1, 3]


def signs_in(bench: Bench, server: str, who: SignedInAs) -> None:
    add(bench, server, (FILES / f"{server.rstrip('2')}.toml").read_text())
    bench.broker.ends[server] = None
    bench.broker.whose[server] = who


JO = SignedInAs("jo", "jo@larkspur.example", company=False)
SAM = SignedInAs("sam", "sam@halyard.example", company=True)


def test_a_key_is_offered_to_the_same_person_s_other_app(bench: Bench) -> None:
    signs_in(bench, "gmail", JO)
    found = offered(bench)
    assert found["calendar"].keys_of == ("gmail",)
    # One more Gmail account is another person's, whom Jo's key would refuse.
    assert found["gmail"].keys_of == ()
    assert found["slack"].keys_of == ()
    # What is left to say with that key has no page to open.
    assert [step.page for step in found["calendar"].again] == [None]


def test_each_person_s_key_is_offered_once_and_only_where_they_are_not_in_yet(
    bench: Bench,
) -> None:
    signs_in(bench, "gmail", JO)
    signs_in(bench, "gmail2", SAM)
    assert offered(bench)["calendar"].keys_of == ("gmail", "gmail2")
    signs_in(bench, "calendar", JO)
    assert offered(bench)["calendar"].keys_of == ("gmail2",)
    assert offered(bench)["gmail"].keys_of == ()


def test_a_sign_in_that_says_no_name_offers_no_key(bench: Bench) -> None:
    signs_in(bench, "gmail", JO)
    del bench.broker.whose["gmail"]
    assert offered(bench)["calendar"].keys_of == ()


def test_a_file_of_yours_with_another_sign_in_offers_no_key(bench: Bench) -> None:
    signs_in(bench, "gmail", JO)
    path = mapping_path(str(bench.review.own), "gmail")
    text = path.read_text()
    assert "client_secret = true" in text
    path.write_text(text.replace("client_secret = true", "client_secret = false"))
    assert offered(bench)["calendar"].keys_of == ()
