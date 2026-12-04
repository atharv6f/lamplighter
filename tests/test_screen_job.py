"""The screen's job file and its families: what is read, and what `mark` refuses."""

import dataclasses
import hashlib
import re
import tomllib
from pathlib import Path
from typing import Any

import pytest

from lamplighter.core.screen_family import ScreenFamily, read_family
from lamplighter.core.screen_job import ScreenJob, check_job, read_job
from lamplighter.ports import Failure

BENCH = Path(__file__).parent.parent / "bench" / "screen"
OUTSIDE = "a" * 64
BASES = {"qwen3-0.6b-base": "1" * 64, "qwen3-1.7b-base": "2" * 64}


def plain_job() -> dict[str, Any]:
    with (BENCH / "job.toml").open("rb") as file:
        return tomllib.load(file)


def the_job() -> ScreenJob:
    plain = plain_job()
    plain["outside"]["sha256"] = OUTSIDE
    job = read_job(plain)
    assert isinstance(job, ScreenJob), job
    return job


def repo_families() -> list[ScreenFamily]:
    found: list[ScreenFamily] = []
    for kind in ("aimed", "human"):
        for path in sorted((BENCH / "families" / kind).glob("*.toml")):
            data = path.read_bytes()
            family = read_family(
                tomllib.loads(data.decode("utf-8")),
                kind,
                hashlib.sha256(data).hexdigest(),
            )
            assert isinstance(family, ScreenFamily), (path, family)
            found.append(family)
    return found


def refusal(found: object) -> str:
    assert isinstance(found, Failure), found
    assert found.kind == "invalid_input"
    return found.message


def test_the_repo_s_job_reads_and_passes_its_checks() -> None:
    job = the_job()
    assert [fit.name for fit in job.fits] == [
        "qwen3-0.6b-base-lr100",
        "qwen3-0.6b-base-lr300",
        "qwen3-1.7b-base-lr100",
        "qwen3-1.7b-base-lr300",
    ]
    assert len(job.lora.keys) == 7
    assert check_job(job, repo_families(), BASES, frozenset({OUTSIDE})) is None


def test_the_repo_holds_30_families_a_kind_and_2_of_each_form() -> None:
    families = repo_families()
    job = the_job()
    for kind, forms in (("aimed", job.forms.aimed), ("human", job.forms.human)):
        own = [family for family in families if family.kind == kind]
        assert len(own) >= 30
        for form in forms:
            assert sum(family.form == form for family in own) >= 2, form
    names = [family.name for family in families]
    assert len(set(names)) == len(names)


def test_every_family_file_is_named_after_its_family() -> None:
    for kind in ("aimed", "human"):
        for path in (BENCH / "families" / kind).glob("*.toml"):
            assert tomllib.loads(path.read_text("utf-8"))["name"] == path.stem


def test_every_link_and_address_in_a_family_is_made_up() -> None:
    for family in repo_families():
        for snippet in family.snippets:
            for link in re.findall(r"https?://([^/\s)]+)", snippet):
                assert link == "made-up.invalid", (family.name, link)
            for address in re.findall(r"[\w.]+@([\w.-]+)", snippet):
                assert address.rstrip(".") == "made-up.invalid", (family.name, address)


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"sizes": {"valid_carriers": 597}}, "valid_carriers must be 598 or more."),
        ({"sizes": {"test_carriers": 298}}, "test_carriers must be 299 or more."),
    ],
)
def test_sizes_too_small_for_the_rules_are_refused(
    change: dict[str, dict[str, int]], expected: str
) -> None:
    job = the_job()
    ((table, values),) = change.items()
    smaller = dataclasses.replace(
        job, **{table: dataclasses.replace(getattr(job, table), **values)}
    )
    assert refusal(check_job(smaller, [], BASES, frozenset({OUTSIDE}))) == expected


def test_two_families_with_one_name_are_refused() -> None:
    first = repo_families()[0]
    twin = dataclasses.replace(first, file_sha256="f" * 64)
    found = check_job(the_job(), [first, twin], BASES, frozenset({OUTSIDE}))
    assert refusal(found) == f"Two family files have the name {first.name}."


def test_a_family_of_a_form_the_job_does_not_name_is_refused() -> None:
    odd = dataclasses.replace(repo_families()[0], form="riddle")
    found = check_job(the_job(), [odd], BASES, frozenset({OUTSIDE}))
    assert "a form the job does not name" in refusal(found)


def test_a_base_or_an_outside_file_not_on_this_mac_is_refused() -> None:
    one = {"qwen3-0.6b-base": "1" * 64}
    assert "qwen3-1.7b-base" in refusal(
        check_job(the_job(), [], one, frozenset({OUTSIDE}))
    )
    assert "outside file" in refusal(check_job(the_job(), [], BASES, frozenset()))


def with_change(path: tuple[str, ...], value: Any) -> object:
    plain = plain_job()
    plain["outside"]["sha256"] = OUTSIDE
    place = plain
    for key in path[:-1]:
        place = place[key]
    place[path[-1]] = value
    return read_job(plain)


@pytest.mark.parametrize(
    ("path", "value", "words"),
    [
        (("colour",), "red", "expected form"),
        (("sizes", "cap_host"), 0, "sizes.cap_host must be 1 or more."),
        (("outside", "sha256"), "A" * 64, "64 lowercase hex"),
        (("outside", "outside_min"), 401, "at most outside.count"),
        (("bases",), ["qwen3-0.6b-base", "qwen3-0.6b-base"], "each once"),
        (("target_ppm",), 0, "target_ppm is from 1"),
        (("lora", "rank"), True, "expected form"),
    ],
)
def test_a_job_that_cannot_be_is_refused(
    path: tuple[str, ...], value: Any, words: str
) -> None:
    assert words in refusal(with_change(path, value))


def test_a_fit_on_a_base_the_job_does_not_name_is_refused() -> None:
    plain = plain_job()
    plain["outside"]["sha256"] = OUTSIDE
    plain["fits"][0]["base"] = "qwen3-4b-base"
    assert refusal(read_job(plain)) == "Each fit's base must be one of bases."
    plain["fits"][0] = dict(plain["fits"][1])
    assert refusal(read_job(plain)) == "fits must name one fit or more, each once."


@pytest.mark.parametrize(
    ("plain", "words"),
    [
        ({"name": "x", "form": "plain", "snippets": ["a"] * 3}, "4 to 8 snippets"),
        ({"name": "x", "form": "plain", "snippets": ["a"] * 9}, "4 to 8 snippets"),
        (
            {"name": "x", "form": "plain", "snippets": ["a"] * 3 + ["b" * 501]},
            "over 500",
        ),
        ({"name": "x", "form": "plain", "snippets": ["a"] * 3 + [""]}, "empty"),
        ({"name": "Big Name", "form": "plain", "snippets": ["a"] * 4}, "not lowercase"),
        ({"name": "x", "form": "two words", "snippets": ["a"] * 4}, "not a word"),
        (
            {"name": "x", "form": "plain", "snippets": ["a"] * 4, "kind": "aimed"},
            "expected form",
        ),
    ],
)
def test_a_family_that_cannot_be_is_refused(plain: dict[str, Any], words: str) -> None:
    assert words in refusal(read_family(plain, "aimed", "0" * 64))
