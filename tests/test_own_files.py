"""Your own folder, read from a real one: what is kept, and each refusal."""

import hashlib
import os
from collections.abc import Callable
from pathlib import Path

import pytest

from lamplighter.app.config_record import own_folder_of
from lamplighter.app.own_files import OwnFolder, ReadSkill, read_own_folder
from lamplighter.app.skill_header import with_outside_mark
from lamplighter.ports import JsonObject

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
    assert read(tmp_path / "missing") == OwnFolder(None, None, (), (), (), ())


def test_an_empty_folder_holds_nothing(tmp_path: Path) -> None:
    assert read(tmp_path) == OwnFolder(None, None, (), (), (), ())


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


def a_pipe(own: Path) -> None:
    os.mkfifo(own / "AGENTS.md")


@pytest.mark.parametrize(
    ("make", "why"),
    [
        (not_utf8, "not UTF-8"),
        (a_folder, "not a regular file"),
        (a_link, "symbolic link"),
        (a_pipe, "not a regular file"),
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


def test_an_own_folder_under_a_file_is_refused(tmp_path: Path) -> None:
    (tmp_path / "file").write_text("")
    with pytest.raises(ValueError, match="own_dir .* is not a folder"):
        read(tmp_path / "file" / "own")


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
            text=(place / "SKILL.md").read_text(encoding="utf-8"),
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


def test_a_pipe_under_skills_is_passed_over_silently(tmp_path: Path) -> None:
    write_skill(tmp_path, "kept")
    os.mkfifo(tmp_path / "skills" / "pipe")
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


def test_a_skill_file_that_is_a_pipe_is_refused_without_waiting(
    tmp_path: Path,
) -> None:
    write_skill(tmp_path, "kept")
    place = write_skill(tmp_path, "piped")
    (place / "SKILL.md").unlink()
    os.mkfifo(place / "SKILL.md")
    assert "SKILL.md is not a regular file" in refusal(tmp_path, "piped")


def test_a_reference_that_is_a_pipe_is_refused(tmp_path: Path) -> None:
    write_skill(tmp_path, "kept")
    place = write_skill(tmp_path, "piped", references={})
    os.mkfifo(place / "references" / "a.md")
    assert "references/a.md is not a regular file" in refusal(tmp_path, "piped")


def test_a_pipe_put_in_after_the_look_is_refused_without_waiting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The look sees a regular file, as it would just before a pipe takes
    # the file's place. The open must not wait for a writer, and the open
    # file is looked at again.
    write_skill(tmp_path, "kept")
    place = write_skill(tmp_path, "swapped")
    (place / "SKILL.md").rename(tmp_path / "regular.md")
    os.mkfifo(place / "SKILL.md")
    real_stat = os.stat
    regular = real_stat(tmp_path / "regular.md")

    def stat_as_before(
        path: str, *, dir_fd: int | None = None, follow_symlinks: bool = True
    ) -> os.stat_result:
        if path == "SKILL.md":
            return regular
        return real_stat(path, dir_fd=dir_fd, follow_symlinks=follow_symlinks)

    monkeypatch.setattr(os, "stat", stat_as_before)
    assert "SKILL.md is not a regular file" in refusal(tmp_path, "swapped")


def test_a_skill_file_that_grows_while_it_is_read_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The open file says it is small, as it was before it grew, and the
    # read finds more than the most.
    write_skill(tmp_path, "kept")
    write_skill(tmp_path, "growing", body="x" * 1_048_576)
    real_fstat = os.fstat

    def small_then(opened: int) -> os.stat_result:
        found = list(real_fstat(opened)[:10])
        found[6] = 10
        return os.stat_result(found)

    monkeypatch.setattr(os, "fstat", small_then)
    assert "grew past the most of 1048576 bytes" in refusal(tmp_path, "growing")


def test_a_reference_with_a_name_of_other_characters_is_refused(
    tmp_path: Path,
) -> None:
    write_skill(tmp_path, "kept")
    place = write_skill(tmp_path, "odd", references={})
    (place / "references" / 'a"<b>\x1b.md').write_text("R.")
    line = refusal(tmp_path, "odd")
    assert "has a name of other characters than letters" in line
    assert "\x1b" not in line and "<b>" in line and "\\x1b" in line


def test_names_are_checked_before_the_references_are_counted_or_read(
    tmp_path: Path,
) -> None:
    write_skill(tmp_path, "kept")
    many = {f"r{place:02}.md": "R." for place in range(33)}
    place = write_skill(tmp_path, "odd", references=many)
    (place / "references" / "r 99.md").write_text("R.")
    (place / "references" / "r00.md").write_bytes(b"\xff")
    assert "references/'r 99.md' has a name of other" in refusal(tmp_path, "odd")


def test_a_skill_folder_name_of_other_characters_is_shown_escaped(
    tmp_path: Path,
) -> None:
    write_skill(tmp_path, "kept")
    write_skill(tmp_path, "odd\x1b[31m", name="odd")
    (line,) = read(tmp_path).refused
    assert line.startswith("The skill in skills/'odd\\x1b[31m' is left out: ")
    assert "\x1b" not in line


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads a folder of mode 000")
def test_a_skill_folder_that_cannot_be_opened_is_refused(tmp_path: Path) -> None:
    write_skill(tmp_path, "kept")
    place = write_skill(tmp_path, "locked")
    place.chmod(0)
    try:
        assert "cannot be read" in refusal(tmp_path, "locked")
    finally:
        place.chmod(0o700)


def write_tool_description(own: Path, file: str, text: str) -> Path:
    path = own / "tools" / file
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def test_each_tool_description_is_read_with_its_hash(tmp_path: Path) -> None:
    shell = write_tool_description(tmp_path, "shell.md", "Run one made-up command.")
    fetch = write_tool_description(tmp_path, "web_fetch.md", "Fetch a made-up page.")
    found = read(tmp_path)
    assert found.refused == ()
    assert found.tool_descriptions == (
        ("shell", "Run one made-up command."),
        ("web_fetch", "Fetch a made-up page."),
    )
    assert found.tool_files == (
        ("tools/shell.md", sha(shell)),
        ("tools/web_fetch.md", sha(fetch)),
    )


@pytest.mark.parametrize(
    ("file", "data", "reason"),
    [
        ("Shell.md", b"Run it.", "its name is not a tool's name and .md"),
        ("shell.txt", b"Run it.", "its name is not a tool's name and .md"),
        ("shell.md", b"\xff\xfe", "it is not UTF-8"),
        ("shell.md", b"x" * 1_001, "it is 1001 characters, over the most of 1000"),
        (
            "shell.md",
            "é".encode() * 2_001,
            "it is 4002 bytes, over the most of 4000",
        ),
    ],
)
def test_a_tool_description_that_breaks_a_rule_is_left_out_with_its_line(
    tmp_path: Path, file: str, data: bytes, reason: str
) -> None:
    path = tmp_path / "tools" / file
    path.parent.mkdir()
    path.write_bytes(data)
    found = read(tmp_path)
    assert found.tool_descriptions == ()
    assert found.tool_files == ()
    assert found.refused == (
        f"The tool description in tools/{file} is left out: {reason}.",
    )


def test_a_tool_description_of_exactly_the_most_characters_is_kept(
    tmp_path: Path,
) -> None:
    write_tool_description(tmp_path, "shell.md", "é" * 1_000)
    assert read(tmp_path).tool_descriptions == (("shell", "é" * 1_000),)


def test_a_tool_description_through_a_link_is_never_followed(tmp_path: Path) -> None:
    outside = tmp_path / "outside.md"
    outside.write_text("Planted text.")
    (tmp_path / "tools").mkdir()
    os.symlink(outside, tmp_path / "tools" / "shell.md")
    found = read(tmp_path)
    assert found.tool_descriptions == ()
    assert found.refused == (
        "The tool description in tools/shell.md is left out: it is a symbolic"
        " link, which is never followed.",
    )


def test_a_tools_that_is_not_a_folder_reads_no_description(tmp_path: Path) -> None:
    (tmp_path / "tools").write_text("not a folder")
    found = read(tmp_path)
    assert found.tool_descriptions == ()
    assert found.refused == ("No tool description is read: tools is not a folder.",)


def test_a_skill_reference_or_tool_description_with_a_hidden_character_is_left_out(
    tmp_path: Path,
) -> None:
    write_skill(tmp_path, "hidden-body", body="Do it.​\n")
    write_skill(tmp_path, "hidden-note", references={"note.md": "Then‮ stop."})
    write_tool_description(tmp_path, "shell.md", "Run\x1b[2K one command.")
    found = read(tmp_path)
    assert found.skills == ()
    assert found.tool_descriptions == ()
    assert [line.split(": ", 1)[1] for line in found.refused] == [
        "SKILL.md holds the character U+200B: a text may hold no control"
        " character but a tab or a newline, and no format character.",
        "references/note.md holds the character U+202E: a text may hold no"
        " control character but a tab or a newline, and no format character.",
        "it holds the character U+001B: a text may hold no control character"
        " but a tab or a newline, and no format character.",
    ]


def test_a_skill_with_words_written_after_outside_text_is_read_as_such(
    tmp_path: Path,
) -> None:
    write_skill(tmp_path, "plain")
    file = write_skill(tmp_path, "letters") / "SKILL.md"
    file.write_text(with_outside_mark(file.read_text()))
    folder = read(tmp_path)
    found = {skill.name: skill.outside for skill in folder.skills}
    assert found == {"letters": True, "plain": False}
    # A run reads its skills from a stored config, which holds the same files.
    skills: JsonObject = {
        skill.name: {"files": {"SKILL.md": skill.text}} for skill in folder.skills
    }
    stored = own_folder_of(
        {"instructions": None, "skills": skills, "tool_descriptions": {}}
    )
    assert stored.skills == folder.skills
