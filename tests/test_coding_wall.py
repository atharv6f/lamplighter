"""The rules a coding session's wall adds to a profile, and where they go."""

import re

import pytest

from lamplighter.adapters.seatbelt import CodingWall
from lamplighter.adapters.seatbelt.coding_wall import coding_rules
from lamplighter.adapters.seatbelt.profile import (
    PROFILES,
    coding_profile_text,
    profile_text,
)
from lamplighter.ports import FrozenPath

WORK = "/made/up/copies/w1"
SCRATCH = "/made/up/scratch/w1"
MARKER = "/made/up/walls/w1"


def wall(*frozen: FrozenPath, loopback: tuple[int, ...] | None = None) -> CodingWall:
    return CodingWall(frozen, loopback, MARKER)


def rules(*frozen: FrozenPath, loopback: tuple[int, ...] | None = None) -> list[str]:
    return coding_rules(wall(*frozen, loopback=loopback), (WORK, SCRATCH)).split("\n")


def test_the_marker_and_its_twin_alone_are_opened_to_reads() -> None:
    assert rules() == [
        f'(allow file-read* (literal "{MARKER}") (literal "{MARKER}.twin"))'
    ]


def test_a_frozen_file_and_folder_are_closed_to_writes() -> None:
    found = rules(
        FrozenPath("file", f"{WORK}/tests/test_prices.py"),
        FrozenPath("folder", f"{SCRATCH}/.save-git"),
    )
    assert found[1:3] == [
        f'(deny file-write* (literal "{WORK}/tests/test_prices.py"))',
        f'(deny file-write* (subpath "{SCRATCH}/.save-git"))',
    ]


def test_each_folder_above_a_frozen_file_is_closed_to_renames_and_making() -> None:
    found = rules(
        FrozenPath("file", f"{WORK}/tests/unit/test_prices.py"),
        FrozenPath("folder", f"{SCRATCH}/venv"),
    )
    # The two folders themselves are kept by the base wall's own rules.
    assert found[3:] == [
        f'(deny file-write-create file-write-unlink (literal "{WORK}/tests"))',
        f'(deny file-write-create file-write-unlink (literal "{WORK}/tests/unit"))',
    ]


def test_a_kept_folder_is_closed_to_renames_and_not_to_new_files() -> None:
    assert rules(FrozenPath("kept", f"{WORK}/tests"))[1:] == [
        f'(deny file-write-unlink (literal "{WORK}/tests"))'
    ]


def test_a_runner_name_is_refused_in_every_folder_of_the_copy_in_any_case() -> None:
    (rule,) = rules(FrozenPath("name", "conftest.py"))[1:]
    found = re.fullmatch(r'\(deny file-write\* \(regex #"(.*)"\)\)', rule)
    assert found is not None
    pattern = re.compile(found.group(1))
    for path in ("conftest.py", "tests/Conftest.py", "a/b/CONFTEST.PY"):
        assert pattern.search(f"{WORK}/{path}"), path
    for path in ("conftest.pyc", "my_conftest.py", "tests/conftestXpy"):
        assert not pattern.search(f"{WORK}/{path}"), path
    assert not pattern.search(f"{SCRATCH}/conftest.py")
    assert not pattern.search("/made/up/copies/w12/conftest.py")


def test_an_odd_character_in_the_work_folder_is_matched_loosely() -> None:
    odd = '/made/up/a "b"\\c.d'
    text = coding_rules(
        CodingWall((FrozenPath("name", "x"),), None, MARKER), (odd, SCRATCH)
    )
    pattern = text.split("\n")[1].removeprefix('(deny file-write* (regex #"')
    assert pattern == '^/made/up/a..b..c\\.d(/.*)?/[xX]$"))'


def test_a_path_with_a_quote_is_written_as_the_profile_language_reads_it() -> None:
    found = rules(FrozenPath("file", f'{WORK}/tests/say "hi"\\.py'))
    assert found[1] == (
        f'(deny file-write* (literal "{WORK}/tests/say \\"hi\\"\\\\.py"))'
    )


def test_loopback_opens_the_macs_own_addresses_and_shuts_its_ports() -> None:
    assert rules(loopback=(6006, 4317, 6006))[1:] == [
        '(allow network-outbound (remote ip4 "localhost:*")'
        ' (remote ip6 "localhost:*"))',
        '(allow network-bind (local ip4 "localhost:*") (local ip6 "localhost:*"))',
        '(allow network-inbound (local ip4 "localhost:*") (local ip6 "localhost:*"))',
        '(deny network-outbound (remote ip4 "*:4317") (remote ip6 "*:4317"))',
        '(deny network-bind (local ip4 "*:4317") (local ip6 "*:4317"))',
        '(deny network-inbound (local ip4 "*:4317") (local ip6 "*:4317"))',
        '(deny network-outbound (remote ip4 "*:6006") (remote ip6 "*:6006"))',
        '(deny network-bind (local ip4 "*:6006") (local ip6 "*:6006"))',
        '(deny network-inbound (local ip4 "*:6006") (local ip6 "*:6006"))',
    ]


def test_no_loopback_adds_no_network_rule() -> None:
    assert not any("network" in line for line in rules(FrozenPath("kept", WORK)))


@pytest.mark.parametrize("profile", list(PROFILES))
def test_the_rules_go_after_the_writes_and_before_the_store_and_protected(
    profile: str,
) -> None:
    added = '(deny file-write* (literal "/made/up/x"))'
    text = coding_profile_text(profile, 2, added)  # type: ignore[arg-type]
    plain = profile_text(profile, 2)  # type: ignore[arg-type]
    lines = text.splitlines()
    at = lines.index(added)
    state = '(deny file-read* file-write* (subpath (param "STATE")))'
    assert lines.index(state) == at + 1
    assert [line for line in lines if line != added] == plain.splitlines()
    assert lines[-1] == plain.splitlines()[-1]
