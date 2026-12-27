"""Finding the one skill in a file, and never unpacking more than a skill may hold."""

import io
import zipfile

import pytest

from lamplighter.adapters.skill_folder import (
    BAD_ZIP,
    MOST_TEXT_BYTES,
    NO_SKILL,
    TOO_LARGE,
    skill_in_file,
)
from lamplighter.ports import Failure, SkillFolder
from tests.skill_sources import SKILL_TEXT, zipped


def whole(data: bytes) -> dict[str, str | None]:
    found = skill_in_file("a.zip", data)
    assert isinstance(found, SkillFolder), found
    assert found.came_from == "a.zip"
    return {file.path: file.text for file in found.files}


def said(data: bytes) -> str:
    found = skill_in_file("a.zip", data)
    assert isinstance(found, Failure), found
    assert (found.kind, found.effect) == ("invalid_input", "none")
    return found.message


def test_a_skill_file_alone_is_a_skill() -> None:
    assert whole(SKILL_TEXT.encode()) == {"SKILL.md": SKILL_TEXT}
    assert whole(b"\xef\xbb\xbf" + SKILL_TEXT.encode()) == {"SKILL.md": SKILL_TEXT}


def test_only_the_files_of_the_skills_folder_are_taken() -> None:
    files = {
        "pack/README.md": "About the pack.",
        "pack/tidy/SKILL.md": SKILL_TEXT,
        "pack/tidy/a.md": "A.",
        "pack/tidy/run.sh": "ls",
        "__MACOSX/pack/tidy/SKILL.md": "x",
        "pack/tidy/.DS_Store": "x",
    }
    assert whole(zipped(files)) == {
        "SKILL.md": SKILL_TEXT,
        "a.md": "A.",
        "run.sh": None,
    }


def test_a_skill_that_holds_others_is_one_skill() -> None:
    files = {"SKILL.md": SKILL_TEXT, "more/SKILL.md": SKILL_TEXT}
    assert set(whole(zipped(files))) == {"SKILL.md", "more/SKILL.md"}


def test_a_name_that_leads_out_of_the_folder_is_never_a_text() -> None:
    files = {"SKILL.md": SKILL_TEXT, "../../a.md": "x", "a\\b.md": "x"}
    texts = [text for text in whole(zipped(files)).values() if text is not None]
    assert texts == [SKILL_TEXT]


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"", NO_SKILL),
        (b"Plain words.", NO_SKILL),
        (b"\x89PNG\r\n", NO_SKILL),
        (zipped({"README.md": "x"}), NO_SKILL),
        (b"PK\x03\x04 cut short", BAD_ZIP),
        (b"---\n" + b"x" * MOST_TEXT_BYTES, TOO_LARGE),
        (zipped({"SKILL.md": SKILL_TEXT, "a.md": "x" * MOST_TEXT_BYTES}), TOO_LARGE),
        (
            zipped({"SKILL.md": SKILL_TEXT} | {f"{n}.py": "" for n in range(200)}),
            TOO_LARGE,
        ),
    ],
)
def test_a_file_with_no_skill_to_add_says_why(data: bytes, message: str) -> None:
    assert said(data) == message


def test_a_zip_that_hides_its_size_is_not_unpacked_whole() -> None:
    held = io.BytesIO()
    with zipfile.ZipFile(held, "w", zipfile.ZIP_DEFLATED) as packed:
        packed.writestr("SKILL.md", "---\n" + "x" * 5_000_000)
    honest = held.getvalue()
    # Both places a zip writes the size say 100 bytes.
    lying = honest.replace(
        (5_000_004).to_bytes(4, "little"), (100).to_bytes(4, "little")
    )
    assert honest != lying
    # What it said is all that is read, and its sum doesn't fit that.
    assert said(lying) in (BAD_ZIP, TOO_LARGE)
