"""The small YAML reader of a skill header: each form it takes and refuses."""

import pytest

from lamplighter.app.skill_header import (
    SkillFile,
    other_header_lines,
    others_header_lines,
    read_skill_file,
    skill_file_text,
    turned_off,
    turned_on,
    with_outside_mark,
)

BODY = "Fill in the form, then check it.\n"


def skill(header: str, body: str = BODY) -> str:
    return f"---\n{header}---\n{body}"


def test_a_plain_header_gives_its_name_description_and_body() -> None:
    read = read_skill_file(skill("name: pdf-forms\ndescription: Fill in a form\n"))
    assert read == SkillFile("pdf-forms", "Fill in a form", BODY)


def test_the_body_is_everything_after_the_closing_line_as_it_is() -> None:
    body = "\n# Steps\n\n---\nNot a header: the second closing line is body.\n"
    read = read_skill_file(skill("name: a\ndescription: b\n", body))
    assert isinstance(read, SkillFile) and read.body == body


@pytest.mark.parametrize(
    ("value", "read"),
    [
        ('"Fill: a form"', "Fill: a form"),
        ('"Say \\"yes\\" and a \\\\ too"', 'Say "yes" and a \\ too'),
        ("'It''s a form: fill it'", "It's a form: fill it"),
        ("  spaced out   ", "spaced out"),
        ('"true"', "true"),
        ("'3.5'", "3.5"),
        ("3d-tools for a form", "3d-tools for a form"),
        ("Form#1 of 3", "Form#1 of 3"),
    ],
)
def test_a_value_may_be_plain_or_in_either_quotes(value: str, read: str) -> None:
    found = read_skill_file(skill(f"name: a\ndescription: {value}\n"))
    assert isinstance(found, SkillFile) and found.description == read


def test_every_optional_key_and_a_metadata_map_are_read() -> None:
    header = (
        "name: a\n"
        "description: b\n"
        "license: Made-up licence\n"
        "compatibility: Needs a made-up tool\n"
        "allowed-tools: read_file\n"
        "\n"
        "metadata:\n"
        "  author: someone\n"
        '  version: "1.0"\n'
    )
    assert read_skill_file(skill(header)) == SkillFile("a", "b", BODY)


def test_windows_line_breaks_are_read_as_line_breaks() -> None:
    text = "---\r\nname: a\r\ndescription: b\r\n---\r\nbody\r\n"
    assert read_skill_file(text) == SkillFile("a", "b", "body\r\n")


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("name: a\ndescription: b\n", "does not start"),
        ("--- \nname: a\ndescription: b\n---\n", "does not start"),
        ("---\nname: a\ndescription: b\n", "no closing line"),
    ],
)
def test_a_file_without_both_lines_is_refused(text: str, why: str) -> None:
    found = read_skill_file(text)
    assert isinstance(found, str) and why in found


@pytest.mark.parametrize(
    ("header", "why"),
    [
        ("description: b\n", "no name"),
        ("name: a\n", "no description"),
        ("name: a\nname: a\ndescription: b\n", "name twice"),
        ("name: a\ndescription: b\ncolour: red\n", "may not have: colour"),
        ("nme: a\ndescription: b\n", "may not have: nme"),
        ("name: a\ndescription: b\nmetadata: x\n", "must be a map"),
        ("name: a\ndescription: b\nmetadata:\nmetadata:\n", "metadata twice"),
        (
            "name: a\ndescription: b\nmetadata:\n  k: one\n  k: two\n",
            "metadata.k twice",
        ),
        ("name: a\ndescription: b\nmetadata:\n    deep: x\n", "not key: value"),
        ("name: a\ndescription: b\nmetadata:\n\tk: v\n", "tab"),
        ("\tname: a\ndescription: b\n", "tab"),
        ("name: a\ndescription: b\tc\n", "tab"),
        ("name: a\ndescription: b\t# a comment\n", "tab"),
        ("name: a\ndescription: b\x00\n", "control"),
        ("name: a\ndescription: b\rc\n", "control"),
        ("name: a\ndescription: b\x85c\n", "control"),
        ("name: a\ndescription: b\u2028c\n", "control"),
        ("name: a\ndescription: b\u2029c\n", "control"),
        ("name: a\ndescription: \ufeffb\n", "control"),
        ("name: a\ndescription: b\x0b\n", "control"),
        ("name: a\ndescription: b\nmetadata:\n  true: v\n", "metadata key true"),
        ("name: a\ndescription: b\nmetadata:\n  42: v\n", "metadata key 42"),
        ("name: a\ndescription: b\nmetadata:\n  1.5: v\n", "metadata key 1.5"),
        ("name: a\ndescription:\n", "no value"),
        ("name: a\ndescription:b\n", "no value"),
        ("name: a\n description: b\n", "not key: value"),
        ("name: a\ndescription: b\n# a comment\n", "not key: value"),
        ("name: a\n- item\ndescription: b\n", "not key: value"),
    ],
)
def test_a_header_outside_the_small_form_is_refused(header: str, why: str) -> None:
    found = read_skill_file(skill(header))
    assert isinstance(found, str) and why in found, found


@pytest.mark.parametrize(
    "value",
    [
        "| block",
        "> folded",
        "[a, list]",
        "{a: map}",
        "&anchor text",
        "*alias",
        "!tag text",
        "%reserved",
        "@reserved",
        "`reserved",
        "- item",
        "? key",
        "-",
        "?",
        "=",
        "<<",
        ", a list",
        "] closed",
        "} closed",
        "-_",
        "+_",
        "._",
        "2026-11-28 10:30:00",
        "2026-11-28T10:30:00Z",
        "2026-11-28t10:30:00.5+01:00",
        "Fill: a form",
        "Fill a form # with a comment",
        "Fill it, #1 of 3",
        "ends in a colon:",
        "true",
        "No",
        "null",
        "~",
        "42",
        "3.5",
        "-1e3",
        "0x1f",
        "2026-11-28",
        ".inf",
        '"unclosed',
        '"one" and more',
        '"a \\n escape"',
        '"a " inside"',
        "'unclosed",
        "'a ' inside'",
    ],
)
def test_a_value_yaml_would_read_as_something_else_is_refused(value: str) -> None:
    found = read_skill_file(skill(f"name: a\ndescription: {value}\n"))
    assert isinstance(found, str) and "description" in found, found


@pytest.mark.parametrize(
    "name",
    ["", "A", "pdf_forms", "-pdf", "pdf-", "pdf--forms", "p" * 65, "pdf forms"],
)
def test_a_name_that_breaks_the_rule_is_refused(name: str) -> None:
    found = read_skill_file(skill(f'name: "{name}"\ndescription: b\n'))
    assert isinstance(found, str) and "name" in found, found


def test_a_name_of_64_and_a_description_of_1024_characters_are_taken() -> None:
    name, description = "p" * 64, "d" * 1_024
    found = read_skill_file(skill(f"name: {name}\ndescription: {description}\n"))
    assert found == SkillFile(name, description, BODY)


@pytest.mark.parametrize(
    ("header", "why"),
    [
        (f"name: a\ndescription: {'d' * 1_025}\n", "1,024"),
        ('name: a\ndescription: ""\n', "1,024"),
        (f"name: a\ndescription: b\ncompatibility: {'c' * 501}\n", "500"),
    ],
)
def test_a_value_over_its_length_is_refused(header: str, why: str) -> None:
    found = read_skill_file(skill(header))
    assert isinstance(found, str) and why in found, found


@pytest.mark.parametrize(
    "text",
    [
        skill("name: a\ndescription: b\n"),
        skill("name: a\ndescription: b\nmetadata:\n  author: someone\n"),
        skill("name: a\nmetadata:\n  author: someone\ndescription: b\n"),
        skill("name: a\ndescription: b\nmetadata:\n"),
        "---\r\nname: a\r\ndescription: b\r\n---\r\n" + BODY,
    ],
)
def test_the_outside_mark_is_added_once_and_changes_nothing_else(text: str) -> None:
    before = read_skill_file(text)
    assert isinstance(before, SkillFile) and not before.outside
    marked = with_outside_mark(text)
    assert read_skill_file(marked) == SkillFile("a", "b", before.body, outside=True)
    assert with_outside_mark(marked) == marked
    assert [line for line in text.split("\n") if line not in marked.split("\n")] == []


def test_the_outside_mark_stays_when_the_name_line_and_words_are_edited() -> None:
    marked = with_outside_mark(skill("name: a\ndescription: b\n"))
    edited = skill_file_text("a", "new", "New.\n", other_header_lines(marked))
    assert read_skill_file(edited) == SkillFile("a", "new", "New.\n", outside=True)


# The switch, and a skill someone else wrote.


def test_turning_a_skill_off_and_on_gives_back_the_same_text() -> None:
    plain = skill_file_text("tidy", "Keep it tidy.", "Words.\n")
    marked = with_outside_mark(plain)
    for text in (plain, marked, plain.replace("\n", "\r\n")):
        off = turned_off(text)
        read = read_skill_file(off)
        assert isinstance(read, SkillFile) and not read.on, read
        assert turned_off(off) == off
        assert turned_on(off) == text
        assert turned_on(text) == text


def test_words_in_the_body_are_no_switch() -> None:
    body = 'metadata:\n  turned-off: "yes"\n'
    text = skill_file_text("tidy", "Keep it tidy.", body)
    read = read_skill_file(text)
    assert isinstance(read, SkillFile) and read.on
    assert turned_on(text) == text


def test_the_marks_of_someone_elses_skill_read_back() -> None:
    lines = others_header_lines('made-up.example/a "b": #c', "Lena \\ Park")
    text = skill_file_text("tidy", "Keep it tidy.", "Words.\n", lines)
    read = read_skill_file(text)
    assert isinstance(read, SkillFile), read
    assert (read.came_from, read.written_by) == (
        'made-up.example/a "b": #c',
        "Lena \\ Park",
    )
    assert read.outside and read.on
    assert other_header_lines(text) == lines
