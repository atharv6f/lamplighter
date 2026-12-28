"""A chat puts an earlier version of an artifact back, and doesn't write it again."""

from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from lamplighter.core import artifact_replies as replies
from lamplighter.ports import ArtifactAt, ArtifactVersion, JsonObject, SetTitle
from tests.artifact_chat import ArtifactChat, call, open_chat
from tests.artifact_kit import YOU
from tests.documents.kit import id_of, whole
from tests.sqlite.helpers import run
from tests.test_artifact_calls import (
    change,
    killed_in,
    made_by,
    now,
    you_save,
    you_write,
)

FAULTY = "```chart\ntype: pie\nSat, 3\n```"


@pytest.fixture
def chat(tmp_path: Path) -> ArtifactChat:
    return open_chat(tmp_path)


def back(artifact_id: str, version: int, to: int, **more: Any) -> Any:
    return call("change_artifact", id=artifact_id, version=version, back_to=to, **more)


def write_soup(chat: ArtifactChat, artifact_id: str, version: int, text: str) -> None:
    soup = id_of(now(chat, artifact_id), "Soup")
    chat.run(change(artifact_id, version, {"do": "write", "part": soup, "text": text}))


def as_it_was(chat: ArtifactChat, artifact_id: str, version: int) -> ArtifactAt:
    found = run(chat.world.library.get_at(artifact_id, version))
    assert isinstance(found, ArtifactAt), found
    return found


def test_going_back_gives_the_store_s_own_version(chat: ArtifactChat) -> None:
    artifact_id = made_by(chat)
    first = now(chat, artifact_id)
    write_soup(chat, artifact_id, 1, "- Soup, warm")
    warm: JsonObject = {"page": "#fff4e5"}
    chat.run(change(artifact_id, 2, look=warm))
    (result,) = chat.run(back(artifact_id, 3, 1))
    assert result["is_error"] is False
    assert result["artifact"] == {
        "id": artifact_id,
        "version": 4,
        "what": "changed",
        "type": "document",
    }
    assert "It is version 1 again, exactly." in str(result["text"])
    at = now(chat, artifact_id)
    assert at.version == 4 and at.look == first.look
    assert [(p.part_id, p.body) for p in at.parts] == [
        (p.part_id, p.body) for p in first.parts
    ]
    assert "Soup, warm" in whole(as_it_was(chat, artifact_id, 3))


def test_going_back_is_asked_for_alone(chat: ArtifactChat) -> None:
    artifact_id = made_by(chat)
    write_soup(chat, artifact_id, 1, "- Soup, warm")
    add: JsonObject = {"do": "add", "after": "last", "text": "- Cake"}
    for more in ({"title": "Supper"}, {"changes": [add]}, {"look": {"page": "#fff"}}):
        (result,) = chat.run(back(artifact_id, 2, 1, **more))
        assert replies.BACK_ALONE in str(result["text"])
    assert now(chat, artifact_id).version == 2


def test_going_back_to_what_it_already_is_changes_nothing(chat: ArtifactChat) -> None:
    artifact_id = made_by(chat)
    (result,) = chat.run(back(artifact_id, 1, 1))
    assert replies.SAYS_THAT_ALREADY in str(result["text"])
    assert now(chat, artifact_id).version == 1


def test_what_you_changed_since_it_was_read_is_not_lost(chat: ArtifactChat) -> None:
    artifact_id = made_by(chat)
    write_soup(chat, artifact_id, 1, "- Soup, warm")
    you_write(chat, artifact_id, "Bread", "Rye bread")
    (result,) = chat.run(back(artifact_id, 2, 1))
    assert replies.CHANGED_MEANWHILE in str(result["text"])
    assert now(chat, artifact_id).version == 3


@pytest.mark.parametrize("to", [5, 0])
def test_a_version_never_made_is_told(chat: ArtifactChat, to: int) -> None:
    artifact_id = made_by(chat)
    (result,) = chat.run(back(artifact_id, 1, to))
    assert result["is_error"] is True
    assert now(chat, artifact_id).version == 1


def test_going_back_asks_for_no_mending_and_no_second_reading(
    chat: ArtifactChat,
) -> None:
    artifact_id = made_by(chat, FAULTY)
    chat.run(change(artifact_id, 1, {"do": "add", "after": "last", "text": "Cake"}))
    (result,) = chat.run(back(artifact_id, 2, 1))
    assert "can't be drawn" not in str(result["text"])
    assert "change_artifact" not in str(result["text"])


def test_going_back_before_a_kill_is_told_as_saved(chat: ArtifactChat) -> None:
    artifact_id = made_by(chat)
    write_soup(chat, artifact_id, 1, "- Soup, warm")
    result = killed_in(
        chat,
        back(artifact_id, 2, 1),
        lambda: you_write(chat, artifact_id, "Soup", "Cold soup"),
    )
    made: Any = result["artifact"]
    assert made["version"] == 3
    assert now(chat, artifact_id).version == 4
    assert "Cold soup" in whole(now(chat, artifact_id))


# --- which versions there are


def read(chat: ArtifactChat, artifact_id: str, **more: Any) -> str:
    return chat.one(call("read_artifact", id=artifact_id, **more))


def test_a_reading_lists_what_there_is_to_go_back_to(chat: ArtifactChat) -> None:
    artifact_id = made_by(chat)
    assert "Earlier versions" not in read(chat, artifact_id)
    write_soup(chat, artifact_id, 1, "- Soup, warm")
    you_save(chat, artifact_id, SetTitle("Picnic", "Lunch"))
    chat.run(back(artifact_id, 3, 1))
    you_write(chat, artifact_id, "Soup", "Cold soup")
    head, _, rest = read(chat, artifact_id).partition("\nEarlier versions")
    assert "version 5" in head
    lines = rest.split("\n\n")[0].splitlines()[1:]
    told = [line.split(", ") for line in lines]
    assert [(line[0], line[2]) for line in told] == [
        ("- 4", "you went back to 1"),
        ("- 3", "the user changed it"),
        ("- 2", "you changed Soup"),
        ("- 1", "you made it"),
    ]
    # An earlier version is told only of the ones before it, and a part of none.
    assert "- 3," not in read(chat, artifact_id, version=3)
    part = id_of(now(chat, artifact_id), "Food")
    assert "Earlier versions" not in read(chat, artifact_id, part=part)


def test_of_many_versions_the_newest_and_the_first_are_listed(
    chat: ArtifactChat,
) -> None:
    artifact_id = made_by(chat)
    for version in range(1, 12):
        write_soup(chat, artifact_id, version, f"- Soup {version}")
    lines = [line for line in read(chat, artifact_id).splitlines() if ", you " in line]
    assert [int(line[2:].split(",")[0]) for line in lines] == [
        *range(11, 4, -1),
        1,
    ]


def test_a_version_s_time_is_told_as_your_clock_shows_it() -> None:
    at = "2026-11-26T07:35:12.345Z"
    version = ArtifactVersion(3, at, YOU, "Soup", False, False, False)
    told = replies.earlier_text([version], ZoneInfo("America/Los_Angeles"))
    assert told.splitlines()[-1] == "- 3, 2026-11-25 23:35, the user changed Soup"
