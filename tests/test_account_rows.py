"""The rows of what you chose for each account: read whole or not at all."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from lamplighter.app.account_rows import (
    AccountRow,
    account_rows,
    accounts_by_id,
    next_id,
    row_named,
    rows_path,
    shown_names,
    with_a_main,
    write_rows,
)
from lamplighter.app.account_who import who_path, write_who
from lamplighter.app.connector_approval import copy_path
from lamplighter.app.connector_file import server_names
from lamplighter.app.connector_offers import FILES
from lamplighter.app.settle_accounts import settle_accounts
from lamplighter.ports import SignedInAs
from tests.test_connector_file import HTTP_FILE, limits

HOME = AccountRow("gmail", "gmail", "Home", main=True)
WORK = AccountRow("gmail2", "gmail")


def folders(tmp_path: Path, *servers: str) -> tuple[str, str]:
    """Make your folder with a file for each server, and an empty store."""
    own, store = tmp_path / "own", tmp_path / "store"
    (own / "connectors").mkdir(parents=True)
    store.mkdir()
    for server in servers:
        shipped = (FILES / f"{server.rstrip('0123456789')}.toml").read_bytes()
        (own / "connectors" / f"{server}.toml").write_bytes(shipped)
    return str(own), str(store)


def test_what_is_saved_is_read_back(tmp_path: Path) -> None:
    own, store = folders(tmp_path, "gmail", "gmail2")
    work = AccountRow(
        "gmail2", "gmail", "Work", "private", symbol="bank", colour="plum"
    )
    rows = (HOME, work)
    write_rows(store, rows)
    assert account_rows(own, store, limits(tmp_path)) == rows


def test_a_file_with_no_row_is_an_account_with_nothing_chosen(tmp_path: Path) -> None:
    own, store = folders(tmp_path, "gmail", "gmail2")
    assert account_rows(own, store, limits(tmp_path)) == (
        AccountRow("gmail", "gmail", main=True),
        WORK,
    )


def test_a_row_whose_file_is_gone_counts_as_removed(tmp_path: Path) -> None:
    own, store = folders(tmp_path, "gmail2")
    write_rows(store, (HOME, WORK))
    rows = account_rows(own, store, limits(tmp_path))
    assert not isinstance(rows, str)
    assert [(row.id, row.removed, row.main) for row in rows] == [
        ("gmail", True, False),
        ("gmail2", False, True),
    ]
    assert row_named(rows, "gmail") is None
    assert list(accounts_by_id(rows, store)) == ["gmail2"]


ROW = {
    "id": "gmail",
    "service": "gmail",
    "name": None,
    "use": "fits",
    "main": True,
    "removed": False,
}


def test_a_row_with_no_mark_or_one_not_known_has_the_letter(tmp_path: Path) -> None:
    own, store = folders(tmp_path, "gmail")
    plain = AccountRow("gmail", "gmail", main=True)
    for marked in ({}, {"symbol": "volcano", "colour": ["teal"]}):
        saved = {"v": 1, "accounts": [{**ROW, **marked}]}
        rows_path(store).parent.mkdir(exist_ok=True)
        rows_path(store).write_text(json.dumps(saved))
        assert account_rows(own, store, limits(tmp_path)) == (plain,)


@pytest.mark.parametrize(
    "saved",
    [
        "not json",
        "[" * 100_000,
        json.dumps([ROW]),
        json.dumps({"v": 2, "accounts": [ROW]}),
        json.dumps({"v": 1, "accounts": {"gmail": ROW}}),
        json.dumps({"v": 1, "accounts": [ROW, ROW]}),
        json.dumps({"v": 1, "accounts": [{**ROW, "use": "always"}]}),
        json.dumps({"v": 1, "accounts": [{**ROW, "id": "../gmail"}]}),
        json.dumps({"v": 1, "accounts": [{**ROW, "removed": 0}]}),
    ],
)
def test_rows_that_do_not_read_hold_every_account_back(
    saved: str, tmp_path: Path
) -> None:
    own, store = folders(tmp_path, "gmail")
    write_rows(store, ())
    rows_path(store).write_text(saved)
    assert isinstance(account_rows(own, store, limits(tmp_path)), str)


def test_the_oldest_account_that_fits_is_main_where_none_is() -> None:
    named = AccountRow("gmail", "gmail", use="named", main=True)
    third = AccountRow("gmail3", "gmail")
    slack = AccountRow("slack", "slack")
    rows = with_a_main((named, WORK, third, slack))
    assert [row.id for row in rows if row.main] == ["gmail2", "slack"]
    assert not any(row.main for row in with_a_main((named,)))
    # The one you chose stays, however old another is.
    chosen = AccountRow("gmail3", "gmail", main=True)
    rows = with_a_main((WORK, chosen))
    assert [row.id for row in rows if row.main] == ["gmail3"]


def test_an_id_is_never_given_twice() -> None:
    assert next_id("gmail", ()) == "gmail"
    assert next_id("gmail", ("gmail",)) == "gmail2"
    assert next_id("gmail", ("gmail", "gmail3")) == "gmail2"
    assert next_id("gmail", ("gmail", "gmail2")) == "gmail3"


def test_a_name_is_offered_that_no_other_account_of_the_app_has() -> None:
    whose = {
        "gmail": SignedInAs("1", "jo@larkspur.example", company=False),
        "gmail2": SignedInAs("2", "sam@larkspur.example", company=False),
        "gmail3": SignedInAs("3", "jo@halyard.example", company=True),
        "slack": SignedInAs("4", "Halyard", company=True),
    }
    rows = [
        AccountRow("gmail", "gmail", "personal"),
        AccountRow("gmail2", "gmail"),
        AccountRow("gmail3", "gmail"),
        AccountRow("slack", "slack"),
        AccountRow("notion", "notion"),
    ]
    assert shown_names(rows, whose) == {
        "gmail": "personal",
        "gmail2": "Personal 2",
        "gmail3": "Work",
        "slack": "Work",
        # Nobody has signed in to it yet.
        "notion": "Notion",
    }


def test_an_account_is_given_with_whose_it_is(tmp_path: Path) -> None:
    own, store = folders(tmp_path, "gmail")
    write_who(store, "gmail", SignedInAs("1", "jo@halyard.example", company=True))
    rows = account_rows(own, store, limits(tmp_path))
    assert not isinstance(rows, str)
    account = accounts_by_id(rows, store)["gmail"]
    assert (account.called, account.address) == ("Gmail: Work", "jo@halyard.example")
    assert account.company and account.main


def test_rows_that_are_gone_hold_every_account_back_too(tmp_path: Path) -> None:
    own, store = folders(tmp_path, "gmail")
    write_rows(store, (HOME,))
    rows_path(store).unlink()
    assert isinstance(account_rows(own, store, limits(tmp_path)), str)


def test_an_account_not_known_to_be_yours_alone_counts_as_a_company_s(
    tmp_path: Path,
) -> None:
    own, store = folders(tmp_path, "gmail", "gmail2")
    (Path(own) / "connectors" / "notes.toml").write_text(HTTP_FILE)
    write_who(store, "gmail2", SignedInAs("1", "jo@larkspur.example", company=False))
    rows = account_rows(own, store, limits(tmp_path))
    assert not isinstance(rows, str)
    company = {each.id: each.company for each in accounts_by_id(rows, store).values()}
    # A server of your own never says whose it is.
    assert company == {"gmail": True, "gmail2": False, "notes": False}


def test_a_start_gives_each_file_its_row_so_its_id_is_never_given_again(
    tmp_path: Path,
) -> None:
    own, store = folders(tmp_path, "gmail")
    settle_accounts(own, store, limits(tmp_path))
    (Path(own) / "connectors" / "gmail.toml").unlink()
    rows = account_rows(own, store, limits(tmp_path))
    assert rows == (AccountRow("gmail", "gmail", removed=True),)


def test_a_start_ends_a_disconnect_that_a_kill_cut_short(tmp_path: Path) -> None:
    own, store = folders(tmp_path, "gmail", "gmail2")
    write_rows(store, (HOME, replace(WORK, removed=True)))
    for server in ("gmail", "gmail2"):
        write_who(store, server, SignedInAs("1", "jo@larkspur.example", company=False))
        copy_path(store, server).write_bytes(b"a copy")
    settle_accounts(own, store, limits(tmp_path))
    assert server_names(own) == ["gmail"]
    assert not who_path(store, "gmail2").exists()
    assert not copy_path(store, "gmail2").exists()
    assert who_path(store, "gmail").exists() and copy_path(store, "gmail").exists()


def test_a_start_leaves_rows_that_do_not_read_as_they_are(tmp_path: Path) -> None:
    own, store = folders(tmp_path, "gmail")
    write_rows(store, (HOME,))
    rows_path(store).write_text("cut")
    settle_accounts(own, store, limits(tmp_path))
    assert rows_path(store).read_text() == "cut"
