"""Contract tests for SkillSource: a repository, a site's zip and the fake."""

import asyncio
from collections.abc import Callable, Mapping

import httpx
import pytest

from lamplighter.adapters import FakeSkillSource
from lamplighter.ports import Failure, SkillFolder, SkillSource, SourceFile
from tests.skill_sources import (
    PRIVATE,
    SHAPE_TEXT,
    SKILL_TEXT,
    MadeUpWeb,
    github,
    zipped,
)

ZIP = "https://notes.example/meeting-notes.zip"
FILES = {
    "meeting-notes/SKILL.md": SKILL_TEXT,
    "meeting-notes/references/shape.md": SHAPE_TEXT,
    "meeting-notes/run.py": "print()\n",
}

type Make = Callable[[Mapping[str, str]], tuple[SkillSource, str]]


def repository(files: Mapping[str, str]) -> tuple[SkillSource, str]:
    return github(files).links(), "https://github.com/made-up/skills"


def site(files: Mapping[str, str]) -> tuple[SkillSource, str]:
    return MadeUpWeb({ZIP: httpx.Response(200, content=zipped(files))}).links(), ZIP


def fake(files: Mapping[str, str]) -> tuple[SkillSource, str]:
    if "meeting-notes/SKILL.md" not in files:
        return FakeSkillSource({}), ZIP
    found = tuple(
        SourceFile(
            path.removeprefix("meeting-notes/"), None if path.endswith(".py") else text
        )
        for path, text in sorted(files.items())
    )
    return FakeSkillSource({ZIP: SkillFolder("notes.example", found)}), ZIP


@pytest.fixture(params=[repository, site, fake])
def make(request: pytest.FixtureRequest) -> Make:
    return request.param


def test_the_skill_comes_back_with_its_texts_and_the_names_of_the_rest(
    make: Make,
) -> None:
    source, link = make(FILES)

    found = asyncio.run(source.read(link))

    assert isinstance(found, SkillFolder), found
    assert found.came_from
    assert {file.path: file.text for file in found.files} == {
        "SKILL.md": SKILL_TEXT,
        "references/shape.md": SHAPE_TEXT,
        "run.py": None,
    }


def test_a_link_that_leads_to_no_skill_says_so(make: Make) -> None:
    source, link = make({"README.md": "Nothing here.\n"})

    found = asyncio.run(source.read(link))

    assert isinstance(found, Failure), found
    assert (found.kind, found.effect) == ("invalid_input", "none")


def test_an_address_that_is_not_public_is_never_connected_to() -> None:
    page = httpx.Response(200, content=SKILL_TEXT.encode())
    web = MadeUpWeb({"https://router.example/a": page}, {"router.example": PRIVATE})

    found = asyncio.run(web.links().read("https://router.example/a"))

    assert isinstance(found, Failure), found
    assert found.kind == "invalid_input"
    assert web.asked == []
