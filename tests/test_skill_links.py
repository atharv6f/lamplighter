"""Reading a skill from a link: which links work, and what is never followed."""

import asyncio
import json
import random

import httpx
import pytest

from lamplighter.adapters.skill_links import (
    MOVED,
    NOT_A_LINK,
    NOT_PUBLIC,
    NOTHING_THERE,
    ONLY_HTTPS,
    SLOWER,
)
from lamplighter.ports import Failure, SkillFolder
from tests.skill_sources import (
    PRIVATE,
    PUBLIC,
    SKILL_TEXT,
    MadeUpWeb,
    github,
    zipped,
)

SITE = "https://notes.example"
ANSWER = httpx.Response(200, content=SKILL_TEXT.encode())
TWO = {"a/SKILL.md": SKILL_TEXT, "skills/b/SKILL.md": SKILL_TEXT}
PACKED = httpx.Response(200, headers={"content-encoding": "br"}, content=b"")
TREE = "https://api.github.com/repos/made-up/skills/git/trees/HEAD"


def read(web: MadeUpWeb, link: str) -> SkillFolder | Failure:
    return asyncio.run(web.links().read(link))


def whole(web: MadeUpWeb, link: str) -> SkillFolder:
    found = read(web, link)
    assert isinstance(found, SkillFolder), found
    return found


def said(web: MadeUpWeb, link: str) -> str:
    found = read(web, link)
    assert isinstance(found, Failure), found
    assert found.effect == "none"
    return found.message


def moved_to(place: str) -> httpx.Response:
    return httpx.Response(302, headers={"location": place})


@pytest.mark.parametrize(
    ("link", "where"),
    [
        ("https://github.com/made-up/skills/tree/HEAD/a", "a"),
        ("github.com/made-up/skills/tree/HEAD/skills/b", "skills/b"),
        ("https://github.com/made-up/skills/blob/HEAD/a/SKILL.md", "a"),
        ("https://github.com/made-up/skills/blob/HEAD/a/LICENSE", "a"),
        (
            "https://www.github.com/made-up/skills.git/tree/HEAD/skills?tab=1",
            "skills/b",
        ),
    ],
)
def test_a_link_into_a_repository_names_the_skill(link: str, where: str) -> None:
    found = whole(github(TWO), link)
    assert found.came_from == f"github.com/made-up/skills/{where}"


def test_a_repository_with_several_skills_asks_for_one() -> None:
    assert "2 skills" in said(github(TWO), "https://github.com/made-up/skills")


@pytest.mark.parametrize(
    "link",
    [
        "https://github.com/made-up",
        "https://github.com/made-up/skills/issues/4",
        "https://github.com/made-up/../../user",
        "https://github.com/made-up/none",
    ],
)
def test_a_link_to_no_repository_or_folder_says_so(link: str) -> None:
    assert said(github(TWO), link) == NOTHING_THERE


def test_a_file_that_changed_since_the_list_was_read_is_not_taken() -> None:
    web = github({"SKILL.md": SKILL_TEXT})
    page = "https://raw.githubusercontent.com/made-up/skills/HEAD/SKILL.md"
    web.pages[page] = httpx.Response(200, content=b"---\nother\n")
    assert said(web, "https://github.com/made-up/skills") == MOVED


def test_a_link_to_another_file_in_the_repository_is_not_followed() -> None:
    tree = [{"path": "SKILL.md", "mode": "120000", "type": "blob", "sha": "x"}]
    listed = json.dumps({"tree": tree}).encode()
    web = MadeUpWeb({TREE: httpx.Response(200, content=listed)})
    (file,) = whole(web, "https://github.com/made-up/skills").files
    assert file.text is None
    assert len(web.asked) == 1


def test_a_spent_limit_at_github_is_said() -> None:
    spent = httpx.Response(403, headers={"x-ratelimit-remaining": "0"})
    found = read(MadeUpWeb({TREE: spent}), "https://github.com/made-up/skills")
    assert isinstance(found, Failure)
    assert (found.kind, found.message) == ("throttled", SLOWER)


@pytest.mark.parametrize("answer", [b"", b"[]", b'{"tree": [{}]}', b"[" * 100_000])
def test_a_list_that_cannot_be_read_is_a_failure(answer: bytes) -> None:
    web = MadeUpWeb({TREE: httpx.Response(200, content=answer)})
    found = read(web, "https://github.com/made-up/skills")
    assert isinstance(found, Failure) and found.kind == "unavailable"


@pytest.mark.parametrize(
    ("link", "message"),
    [
        ("", NOT_A_LINK),
        ("two words", NOT_A_LINK),
        ("http://notes.example/a", ONLY_HTTPS),
        ("file:///etc/passwd", ONLY_HTTPS),
        ("https://you:made-up@notes.example/a", NOT_A_LINK),
        ("https://localhost/a", NOT_A_LINK),
        ("https://[bad/a", NOT_A_LINK),
        (f"{SITE}/{'a' * 3_000}", NOT_A_LINK),
    ],
)
def test_a_text_that_is_no_link_is_never_asked_for(link: str, message: str) -> None:
    web = MadeUpWeb({f"{SITE}/a": ANSWER})
    assert said(web, link) == message
    assert web.asked == []


def test_a_redirect_is_followed_and_the_last_place_is_named() -> None:
    web = MadeUpWeb({f"{SITE}/a": moved_to("/b"), f"{SITE}/b": ANSWER})
    assert whole(web, f"{SITE}/a?key=made-up").came_from == "notes.example/b"
    assert [address for address, _ in web.asked] == [PUBLIC, PUBLIC]


@pytest.mark.parametrize(
    ("place", "message"),
    [
        ("https://router.example/b", NOT_PUBLIC),
        ("http://notes.example/b", ONLY_HTTPS),
        ("/a", NOTHING_THERE),
    ],
)
def test_each_redirect_is_checked_as_the_link_was(place: str, message: str) -> None:
    pages = {f"{SITE}/a": moved_to(place), "https://router.example/b": ANSWER}
    web = MadeUpWeb(pages, {"router.example": PRIVATE})
    assert said(web, f"{SITE}/a") == message
    assert PRIVATE not in [address for address, _ in web.asked]


def test_a_packed_or_endless_answer_is_not_read() -> None:
    picture = random.Random(1).randbytes(5_300_000).decode("latin-1")
    large = zipped({"SKILL.md": SKILL_TEXT, "picture.png": picture})
    pages = {
        f"{SITE}/packed": PACKED,
        # It would be a skill if all of it were read.
        f"{SITE}/large": httpx.Response(200, content=large),
    }
    web = MadeUpWeb(pages)
    assert said(web, f"{SITE}/packed") == NOTHING_THERE
    assert "too large" in said(web, f"{SITE}/large")


def test_a_page_of_a_site_is_no_skill() -> None:
    page = httpx.Response(200, content=b"<!doctype html><p>A skill.</p>")
    assert "isn't a skill" in said(MadeUpWeb({f"{SITE}/a": page}), f"{SITE}/a")


def test_a_site_that_is_not_there_is_named() -> None:
    assert "gone.example" in said(MadeUpWeb({}), "https://gone.example/a")


def test_a_zip_at_a_link_is_read() -> None:
    files = {"b/SKILL.md": SKILL_TEXT}
    web = MadeUpWeb({f"{SITE}/a.zip": httpx.Response(200, content=zipped(files))})
    assert whole(web, f"{SITE}/a.zip").files[0].text == SKILL_TEXT
