"""The main model and the backup through the link, each set on its own."""

from pathlib import Path

from lamplighter.app.chosen_routes import private_model
from lamplighter.app.link.wire_models import ModelsParts
from lamplighter.ports import JsonObject
from tests.link.test_models import file_routes, in_use_routes, link_on, listed
from tests.link.version_kit import (
    VersionLink,
    asked,
    refused,
    rows_of,
    version_link,
    version_stores,
)
from tests.settings_text import GOOD, LOCAL, PRIVATE_ROUTE, labelled, with_local

DONE = {"at_pos": 0}


def assign(
    link: VersionLink, use: str, model: str | None, rev: str | None = None
) -> object:
    shown = listed(link).rev if rev is None else rev
    return link.act("model.assign", use=use, model=model, rev=shown)


def confirmed(link: VersionLink, use: str, model: str) -> list[str]:
    """Set the model with the strong yes it asks for, and give the lines shown."""
    shown = listed(link).rev
    confirm, lines = asked(assign(link, use, model, shown), "strong")
    fields = {"use": use, "model": model, "rev": shown, "confirm": confirm}
    assert link.act("model.assign", **fields) == DONE
    return lines


def uses(link: VersionLink) -> tuple[str | None, str | None]:
    found = listed(link)
    return found.main, found.backup


def test_the_main_model_is_the_first_of_the_shared_route(tmp_path: Path) -> None:
    link = link_on(tmp_path, with_local())
    assert uses(link) == ("frontier", None)


def test_a_backup_on_this_mac_is_set_at_once_and_taken_away_again(
    tmp_path: Path,
) -> None:
    link = link_on(tmp_path, with_local())
    assert assign(link, "backup", "local") == DONE
    assert uses(link) == ("frontier", "local")
    assert file_routes(link) == {"private": ["local"], "default": ["frontier", "local"]}
    assert assign(link, "backup", None) == DONE
    assert uses(link) == ("frontier", None)
    assert in_use_routes(link)["default"] == ("frontier",)


def test_a_main_model_that_was_the_backup_leaves_no_backup(tmp_path: Path) -> None:
    link = link_on(tmp_path, with_local())
    assign(link, "backup", "local")
    assert assign(link, "main", "local") == DONE
    assert uses(link) == ("local", None)


def test_a_new_main_model_keeps_the_backup(tmp_path: Path) -> None:
    other = GOOD[: GOOD.index("[[routes]]")].replace('"frontier"', '"second"')
    text = with_local()
    link = link_on(
        tmp_path, text.replace("[[models]]", other.lstrip() + "[[models]]", 1)
    )
    assign(link, "backup", "local")
    assert assign(link, "main", "second") == DONE
    assert uses(link) == ("second", "local")


def test_a_paid_model_where_all_stayed_here_needs_a_strong_yes(tmp_path: Path) -> None:
    text = labelled(with_local(), "frontier", "Claude Opus 5.6")
    link = link_on(tmp_path, text)
    assign(link, "main", "local")
    lines = confirmed(link, "backup", "frontier")
    assert lines[0] == (
        "Claude Opus 5.6 takes over when your main model cannot finish."
    )
    assert uses(link) == ("local", "frontier")
    lines = confirmed(link, "main", "frontier")
    assert lines[0] == "Chats and jobs start on Claude Opus 5.6."
    assert uses(link) == ("frontier", None)


def test_a_model_for_private_chats_changes_nothing_else(tmp_path: Path) -> None:
    second = LOCAL.lstrip().replace('"local"', '"second"')
    link = link_on(
        tmp_path, with_local().replace("[[routes]]", f"{second}\n[[routes]]", 1)
    )
    assert listed(link).private == "local"
    assert assign(link, "private", "second") == DONE
    assert file_routes(link) == {"private": ["second"], "default": ["frontier"]}
    assert listed(link).private == "second"
    assert uses(link) == ("frontier", None)
    # A main model on this Mac answers private chats too.
    assert assign(link, "main", "local") == DONE
    assert listed(link).private == "local"


def test_only_a_model_on_this_mac_answers_private_chats(tmp_path: Path) -> None:
    link = link_on(tmp_path, with_local())
    found = refused(assign(link, "private", "frontier"), "bad_request")
    assert found.message.text == "Only a model on this Mac answers private chats."
    found = refused(assign(link, "private", None), "bad_request")
    assert found.message.text == "Only the backup model can be none."


def test_settings_with_no_private_route_take_no_model_for_it(tmp_path: Path) -> None:
    text = with_local().replace(PRIVATE_ROUTE.lstrip(), "")
    link = link_on(tmp_path, text)
    assert listed(link).private is None
    assert assign(link, "backup", "local") == DONE
    # A private chat takes the shared route then, on this Mac alone.
    assert listed(link).private == "local"
    refused(assign(link, "private", "local"), "bad_request")


def test_the_private_route_is_asked_before_the_shared_one() -> None:
    routes: list[JsonObject] = [
        {"id": "default", "when": "always", "models": ["paid", "second"]},
        {"id": "private", "when": "private", "models": ["paid", "local"]},
    ]
    assert private_model(routes, {"local", "second"}) == "local"


def test_the_private_route_is_never_changed(tmp_path: Path) -> None:
    link = link_on(tmp_path, with_local())
    assign(link, "backup", "local")
    assign(link, "main", "local")
    assert file_routes(link)["private"] == ["local"]


def test_a_longer_ladder_written_by_hand_is_cut_to_the_two_shown(
    tmp_path: Path,
) -> None:
    other = GOOD[: GOOD.index("[[routes]]")].replace('"frontier"', '"second"')
    text = with_local().replace("[[models]]", other.lstrip() + "[[models]]", 1)
    text = text.replace(
        'models = ["frontier"]', 'models = ["frontier", "local", "second"]'
    )
    link = link_on(tmp_path, text)
    assert uses(link) == ("frontier", "local")
    assert assign(link, "main", "second") == DONE
    assert file_routes(link)["default"] == ["second", "local"]


def test_the_model_in_use_already_changes_nothing(tmp_path: Path) -> None:
    link = link_on(tmp_path, with_local())
    count = len(rows_of(link.stores))
    assert assign(link, "main", "frontier", "any") == DONE
    assert len(rows_of(link.stores)) == count


def test_nothing_in_use_gives_no_model_a_use(tmp_path: Path) -> None:
    link = version_link(tmp_path, stores=version_stores(tmp_path, GOOD))
    assert uses(link) == (None, None)


def test_what_a_use_cannot_have_is_refused(tmp_path: Path) -> None:
    link = link_on(tmp_path, with_local())
    found = refused(assign(link, "main", None), "bad_request")
    assert found.message.text == "Only the backup model can be none."
    found = refused(assign(link, "backup", "frontier"), "bad_request")
    assert found.message.text == "The backup model is your main model already."
    refused(assign(link, "main", "gone"), "changed_since_shown")
    assert uses(link) == ("frontier", None)


def test_a_paid_model_with_no_key_is_refused_and_one_here_is_not(
    tmp_path: Path,
) -> None:
    parts = ModelsParts(health=dict, down=lambda: {}, has_key=lambda _: False)
    link = link_on(tmp_path, with_local(), parts)
    assert assign(link, "main", "local") == DONE
    refused(assign(link, "main", "frontier"), "no_key")


def test_a_page_since_changed_is_refused(tmp_path: Path) -> None:
    link = link_on(tmp_path, with_local())
    shown = listed(link).rev
    assign(link, "backup", "local")
    refused(assign(link, "main", "local", shown), "changed_since_shown")


def test_a_draft_that_does_not_load_is_refused(tmp_path: Path) -> None:
    link = link_on(tmp_path, with_local())
    link.edit("\n[run]\nmax_steps = 3\n")
    found = refused(assign(link, "backup", "local"), "changed_since_shown")
    assert "does not load" in found.message.text
