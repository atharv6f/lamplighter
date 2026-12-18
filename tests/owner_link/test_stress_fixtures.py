"""The stress copies of the Mac app's fixtures still hold only what the
service could send, and change only the words a person reads."""

import json
from pathlib import Path
from typing import Any, cast

from scripts.stress_fixtures import FIXTURES, STRESSES, stressed, write_copies
from tests.owner_link.test_app_fixtures import fixture_problems


def test_every_stress_copy_holds_only_what_the_service_could_send(
    tmp_path: Path,
) -> None:
    count = write_copies(FIXTURES, tmp_path)
    assert count == len(STRESSES) * len(list(FIXTURES.glob("*/*.json")))
    problems: list[str] = []
    for path in sorted(tmp_path.rglob("*.json")):
        fixture = cast(dict[str, Any], json.loads(path.read_text()))
        problems += [
            f"{path.relative_to(tmp_path)}: {p}" for p in fixture_problems(fixture)
        ]
    assert problems == []


def test_only_read_words_with_a_space_change() -> None:
    record = {
        "id": "ses_made up",
        "name": "Invoices for 2026",
        "title": "Not read",
        "slug": "no-space",
        "items": [{"text": "Two words"}],
    }
    copy = cast(dict[str, Any], stressed(record, lambda words: words + "!"))
    assert copy == {
        "id": "ses_made up",
        "name": "Invoices for 2026!",
        "title": "Not read",
        "slug": "no-space",
        "items": [{"text": "Two words!"}],
    }


def test_an_added_unseen_character_is_marked_where_it_is() -> None:
    record: dict[str, Any] = {"text": "Plain words", "source": "outside", "unseen": []}
    copy = cast(dict[str, Any], stressed(record, STRESSES["unseen"]))
    text = cast(str, copy["text"])
    marks = cast(list[dict[str, Any]], copy["unseen"])
    assert [text[m["start"] : m["end"]] for m in marks] == [
        "\u200b",
        "\u202e",
        "\u202c",
        "\U000e0041",
    ]
    assert marks[0]["name"] == "ZERO WIDTH SPACE"


def test_long_names_reach_a_hundred_and_twenty_characters() -> None:
    assert len(STRESSES["long"]("Invoices for 2026")) >= 120
