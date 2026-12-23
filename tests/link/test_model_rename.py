"""The name you give a model on this Mac, through the link."""

import json
from pathlib import Path
from typing import Any

import pytest

from lamplighter.app.config_record import read_draft
from lamplighter.app.link.model_entry import shown_as_edit
from lamplighter.ports import Failure
from tests.link.test_app_models import assign, file_models, link_on, shown
from tests.link.test_models import link_on as models_link
from tests.link.test_models import listed
from tests.link.version_kit import (
    VersionLink,
    asked,
    refused,
    rows_of,
)
from tests.settings_text import GOOD, labelled, with_local
from tests.test_model_settings import with_weights

MODEL = "made-up-31b"


def renamed_link(folder: Path) -> VersionLink:
    """Give a link whose main model is an app's, renamed by its owner."""
    link, _ = link_on(folder)
    assign(link)
    assert rename(link, "Work model") == {"at_pos": 0}
    return link


def rename(link: VersionLink, shown_as: str | None, model: str = MODEL) -> object:
    return link.act("model.rename", model=model, shown_as=shown_as)


def test_a_renamed_model_keeps_its_own_name_beside_the_new_one(tmp_path: Path) -> None:
    link = renamed_link(tmp_path)
    [frontier, local] = listed(link).models
    assert (frontier.label, frontier.shown_as) == (None, None)
    assert (local.label, local.shown_as) == ("Made Up 31B", "Work model")
    [gemma, talker] = shown(link).apps[0].models
    assert (gemma.label, gemma.shown_as) == ("Made Up 31B", "Work model")
    assert (talker.label, talker.shown_as) == ("Talker", None)


def test_every_page_that_lists_models_is_told_of_a_new_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    link = renamed_link(tmp_path)
    told: list[tuple[str, ...]] = []
    monkeypatch.setattr(link.context.signals, "collections_changed", told.append)
    refused(rename(link, ""), "bad_request")
    assert told == []
    rename(link, "Home model")
    assert "models" in told[0]


def test_a_new_name_shows_at_once_and_changes_nothing_a_run_does(
    tmp_path: Path,
) -> None:
    link, _ = link_on(tmp_path)
    assign(link)
    before, rows = listed(link), len(rows_of(link.stores))
    rename(link, "Work model")
    assert listed(link).rev != before.rev
    assert len(rows_of(link.stores)) == rows
    draft = read_draft(link.stores.settings)
    assert not isinstance(draft, str)
    assert "Work model" not in json.dumps(draft.record)


def test_a_name_taken_off_leaves_the_model_s_own(tmp_path: Path) -> None:
    link = renamed_link(tmp_path)
    assert rename(link, None) == {"at_pos": 0}
    assert listed(link).models[1].shown_as is None
    assert "shown_as" not in file_models(link)[1]
    # Off already is as good as off.
    assert rename(link, None) == {"at_pos": 0}


def test_only_the_new_name_is_written(tmp_path: Path) -> None:
    link, _ = link_on(tmp_path)
    assign(link)
    before = file_models(link)
    rename(link, 'My "best" one')
    after: list[dict[str, Any]] = file_models(link)
    assert after[1].pop("shown_as") == 'My "best" one'
    assert after == before


def test_a_model_added_again_keeps_the_name_you_gave_it(tmp_path: Path) -> None:
    link = renamed_link(tmp_path)
    settings = link.stores.settings
    # The app moved to another address, so its entry is written again.
    settings.write_text(settings.read_text().replace(":11434", ":11435"))
    assign(link)
    assert ":11434" in settings.read_text()
    assert listed(link).models[1].shown_as == "Work model"


def test_what_a_change_would_do_is_told_with_the_name_you_gave(tmp_path: Path) -> None:
    link, _ = link_on(tmp_path)
    assign(link, None)
    rename(link, "Work model")
    # The paid model you changed by hand makes each change ask first.
    settings = link.stores.settings
    settings.write_text(settings.read_text().replace("made-up-1", "made-up-9"))
    told = "Work model takes over when your main model cannot finish."
    rev = listed(link).rev
    named = link.act("model.assign", use="backup", model=MODEL, rev=rev)
    assert told in asked(named, "strong")[1]
    assert told in asked(assign(link, "backup"), "strong")[1]


def test_a_model_with_tables_of_its_own_keeps_them(tmp_path: Path) -> None:
    link = models_link(tmp_path, with_weights(with_local()))
    before = file_models(link)
    assert rename(link, "Work model", model="local") == {"at_pos": 0}
    after = file_models(link)
    assert after[1].pop("shown_as") == "Work model"
    assert "weights_from" in after[1] and after == before


def test_a_model_taken_out_by_hand_meanwhile_is_not_written_back(
    tmp_path: Path,
) -> None:
    text = labelled(GOOD, "frontier", "Made-up Paid Model")
    assert isinstance(shown_as_edit("gone", "Work model")(text), Failure)


@pytest.mark.parametrize("name", ["", "   ", "x" * 61, "two\nlines"])
def test_a_name_that_cannot_be_shown_is_refused(tmp_path: Path, name: str) -> None:
    link = renamed_link(tmp_path)
    refused(rename(link, name), "bad_request")
    assert listed(link).models[1].shown_as == "Work model"


def test_a_paid_model_keeps_its_name(tmp_path: Path) -> None:
    link = renamed_link(tmp_path)
    before = file_models(link)
    refused(rename(link, "Mine", model="frontier"), "bad_request")
    assert file_models(link) == before


def test_a_model_no_longer_in_the_settings_is_refused(tmp_path: Path) -> None:
    link = renamed_link(tmp_path)
    refused(rename(link, "Mine", model="gone"), "changed_since_shown")


def test_a_draft_that_does_not_load_is_refused_and_kept(tmp_path: Path) -> None:
    link = renamed_link(tmp_path)
    link.stores.settings.write_text("not = [settings")
    refused(rename(link, "Mine"), "changed_since_shown")
    assert link.stores.settings.read_text() == "not = [settings"
