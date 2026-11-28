"""Your own folder, read from a real one: what is kept, and each refusal."""

import hashlib
import os
from collections.abc import Callable
from pathlib import Path

import pytest

from lamplighter.app.own_files import OwnFolder, ReadSkill, read_own_folder

# Made-up instructions and skills.
INSTRUCTIONS = "Answer in metric units.\nSay which files you changed.\n"
MOST_TOKENS = 4_000


def write_skill(
    own: Path,
    folder: str,
    name: str | None = None,
    body: str = "Do the made-up thing.\n",
    references: dict[str, str] | None = None,
) -> Path:
    place = own / "skills" / folder
    place.mkdir(parents=True)
    header = f"name: {name or folder}\ndescription: Made-up skill {folder}\n"
    (place / "SKILL.md").write_text(f"---\n{header}---\n{body}")
    if references is not None:
        (place / "references").mkdir()
        for file, text in references.items():
            (place / "references" / file).write_text(text)
    return place


def read(own: Path) -> OwnFolder:
    return read_own_folder(own, MOST_TOKENS, 2)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_a_folder_that_does_not_exist_holds_nothing(tmp_path: Path) -> None:
    assert read(tmp_path / "missing") == OwnFolder(None, None, (), ())


def test_an_empty_folder_holds_nothing(tmp_path: Path) -> None:
    assert read(tmp_path) == OwnFolder(None, None, (), ())


def test_agents_md_is_read_as_it_is_with_its_hash(tmp_path: Path) -> None:
    (tmp_path / "AGENTS.md").write_text(INSTRUCTIONS)
    found = read(tmp_path)
    assert found.instructions == INSTRUCTIONS
    assert found.instructions_file == ("AGENTS.md", sha(tmp_path / "AGENTS.md"))


def test_agents_md_with_windows_line_breaks_keeps_them(tmp_path: Path) -> None:
    (tmp_path / "AGENTS.md").write_bytes(b"One.\r\nTwo.\r\n")
    assert read(tmp_path).instructions == "One.\r\nTwo.\r\n"


def test_agents_md_at_its_limit_is_read_and_one_byte_more_is_refused(
    tmp_path: Path,
) -> None:
    (tmp_path / "AGENTS.md").write_text("a" * 10)
    assert read_own_folder(tmp_path, 5, 2).instructions == "a" * 10
    (tmp_path / "AGENTS.md").write_text("a" * 11)
    with pytest.raises(ValueError, match="about 6 tokens, over .* of 5"):
        read_own_folder(tmp_path, 5, 2)


def not_utf8(own: Path) -> None:
    (own / "AGENTS.md").write_bytes(b"\xff\xfe")


def a_folder(own: Path) -> None:
    (own / "AGENTS.md").mkdir()


def a_link(own: Path) -> None:
    (own / "AGENTS.md").symlink_to(own / "elsewhere.md")


@pytest.mark.parametrize(
    ("make", "why"),
    [
        (not_utf8, "not UTF-8"),
        (a_folder, "not a regular file"),
        (a_link, "symbolic link"),
    ],
)
def test_agents_md_that_cannot_be_used_stops_everything(
    tmp_path: Path, make: Callable[[Path], None], why: str
) -> None:
    (tmp_path / "elsewhere.md").write_text(INSTRUCTIONS)
    make(tmp_path)
    with pytest.raises(ValueError, match=why):
        read(tmp_path)


def test_an_own_folder_that_is_a_link_is_refused(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    (tmp_path / "own").symlink_to(real)
    with pytest.raises(ValueError, match="symbolic link"):
        read(tmp_path / "own")


def test_an_own_folder_that_is_a_file_is_refused(tmp_path: Path) -> None:
    (tmp_path / "own").write_text("")
    with pytest.raises(ValueError, match="not a folder"):
        read(tmp_path / "own")


def test_a_skill_is_read_with_its_references_and_the_hash_of_each_file(
    tmp_path: Path,
) -> None:
    place = write_skill(
        tmp_path,
        "pdf-forms",
        references={"fields.md": "Field list.", "notes.txt": "Notes.", "x.png": "?"},
    )
    found = read(tmp_path)
    assert found.refused == ()
    assert found.skills == (
        ReadSkill(
            name="pdf-forms",
            description="Made-up skill pdf-forms",
            body="Do the made-up thing.\n",
            references=(("fields.md", "Field list."), ("notes.txt", "Notes.")),
            files=(
                ("skills/pdf-forms/SKILL.md", sha(place / "SKILL.md")),
                (
                    "skills/pdf-forms/references/fields.md",
                    sha(place / "references" / "fields.md"),
                ),
                (
                    "skills/pdf-forms/references/notes.txt",
                    sha(place / "references" / "notes.txt"),
                ),
            ),
        ),
    )


def test_skills_are_read_in_order_of_their_folders(tmp_path: Path) -> None:
    for folder in ("zeta", "alpha", "mid"):
        write_skill(tmp_path, folder)
    assert [skill.name for skill in read(tmp_path).skills] == ["alpha", "mid", "zeta"]


def test_a_hidden_folder_and_a_file_under_skills_are_passed_over_silently(
    tmp_path: Path,
) -> None:
    write_skill(tmp_path, "kept")
    (tmp_path / "skills" / ".hidden").mkdir()
    (tmp_path / "skills" / "README.md").write_text("Not a skill.")
    found = read(tmp_path)
    assert [skill.name for skill in found.skills] == ["kept"]
    assert found.refused == ()


def test_a_folder_under_references_is_passed_over(tmp_path: Path) -> None:
    place = write_skill(tmp_path, "kept", references={"a.md": "A."})
    (place / "references" / "deeper.md").mkdir()
    (skill,) = read(tmp_path).skills
    assert skill.references == (("a.md", "A."),)


def refusal(tmp_path: Path, folder: str) -> str:
    found = read(tmp_path)
    assert [skill.name for skill in found.skills] == ["kept"]
    (line,) = found.refused
    assert line.startswith(f"The skill in skills/{folder} is left out: ")
    return line


def test_a_skill_whose_name_is_not_its_folders_is_refused(tmp_path: Path) -> None:
    write_skill(tmp_path, "kept")
    write_skill(tmp_path, "pdf-forms", name="pdf-form")
    assert "pdf-form, is not the folder's name" in refusal(tmp_path, "pdf-forms")


def test_a_skill_with_a_bad_header_is_refused(tmp_path: Path) -> None:
    write_skill(tmp_path, "kept")
    place = write_skill(tmp_path, "bad")
    (place / "SKILL.md").write_text("---\nname: bad\n---\nbody\n")
    assert "no description" in refusal(tmp_path, "bad")


def test_a_skill_with_no_skill_file_is_refused(tmp_path: Path) -> None:
    write_skill(tmp_path, "kept")
    (tmp_path / "skills" / "empty").mkdir()
    assert "SKILL.md is missing" in refusal(tmp_path, "empty")


def test_a_skill_file_that_is_not_utf8_is_refused(tmp_path: Path) -> None:
    write_skill(tmp_path, "kept")
    place = write_skill(tmp_path, "latin")
    (place / "SKILL.md").write_bytes(b"---\nname: latin\ndescription: \xe9\n---\n")
    assert "SKILL.md is not UTF-8" in refusal(tmp_path, "latin")


def test_a_reference_that_is_not_utf8_is_refused(tmp_path: Path) -> None:
    write_skill(tmp_path, "kept")
    place = write_skill(tmp_path, "latin", references={})
    (place / "references" / "a.md").write_bytes(b"\xe9")
    assert "references/a.md is not UTF-8" in refusal(tmp_path, "latin")


def test_a_skill_folder_that_is_a_link_is_refused(tmp_path: Path) -> None:
    write_skill(tmp_path, "kept")
    elsewhere = write_skill(tmp_path / "elsewhere", "linked")
    (tmp_path / "skills" / "linked").symlink_to(elsewhere)
    assert "symbolic link" in refusal(tmp_path, "linked")


def test_a_skill_file_that_is_a_link_is_refused(tmp_path: Path) -> None:
    write_skill(tmp_path, "kept")
    place = write_skill(tmp_path, "linked")
    (place / "SKILL.md").rename(tmp_path / "real.md")
    (place / "SKILL.md").symlink_to(tmp_path / "real.md")
    assert "SKILL.md is a symbolic link" in refusal(tmp_path, "linked")


def test_a_reference_that_is_a_link_is_refused(tmp_path: Path) -> None:
    write_skill(tmp_path, "kept")
    place = write_skill(tmp_path, "linked", references={})
    (tmp_path / "work.md").write_text("A tool could write this.")
    (place / "references" / "a.md").symlink_to(tmp_path / "work.md")
    assert "references/a.md is a symbolic link" in refusal(tmp_path, "linked")


def test_a_references_folder_that_is_a_link_is_refused(tmp_path: Path) -> None:
    write_skill(tmp_path, "kept")
    place = write_skill(tmp_path, "linked")
    (tmp_path / "refs").mkdir()
    (place / "references").symlink_to(tmp_path / "refs")
    assert "references is a symbolic link" in refusal(tmp_path, "linked")


def test_a_skill_with_more_than_32_references_is_refused(tmp_path: Path) -> None:
    write_skill(tmp_path, "kept")
    many = {f"r{place:02}.md": "R." for place in range(33)}
    write_skill(tmp_path, "many", references=many)
    assert "more than 32 references" in refusal(tmp_path, "many")


def test_32_references_are_taken(tmp_path: Path) -> None:
    write_skill(tmp_path, "kept", references={f"r{n:02}.md": "R." for n in range(32)})
    (skill,) = read(tmp_path).skills
    assert len(skill.references) == 32


def test_a_skill_file_over_a_mebibyte_is_refused_before_it_is_read(
    tmp_path: Path,
) -> None:
    write_skill(tmp_path, "kept")
    write_skill(tmp_path, "huge", body="x" * 1_048_576)
    assert "over the most of 1048576" in refusal(tmp_path, "huge")


def test_a_skills_folder_that_is_a_link_reads_no_skill(tmp_path: Path) -> None:
    write_skill(tmp_path / "elsewhere", "linked")
    (tmp_path / "skills").symlink_to(tmp_path / "elsewhere" / "skills")
    found = read(tmp_path)
    assert found.skills == ()
    assert found.refused == (
        "No skill is read: skills is a symbolic link, which is never followed.",
    )


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads a file of mode 000")
def test_a_skill_file_that_cannot_be_opened_is_refused(tmp_path: Path) -> None:
    write_skill(tmp_path, "kept")
    place = write_skill(tmp_path, "locked")
    (place / "SKILL.md").chmod(0)
    assert "SKILL.md cannot be read" in refusal(tmp_path, "locked")
