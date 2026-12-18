"""The rules a coding session's wall adds to a profile, and where they go."""

import re

import pytest

from lamplighter.adapters.seatbelt import CodingWall
from lamplighter.adapters.seatbelt.coding_wall import coding_rules
from lamplighter.adapters.seatbelt.profile import (
    PROFILES,
    TERMINALS_SHUT,
    coding_profile_text,
    profile_text,
)
from lamplighter.ports import FrozenPath, Profile

WORK = "/made/up/copies/w1"
SCRATCH = "/made/up/scratch/w1"
MARKER = "/made/up/walls/w1"


def wall(*frozen: FrozenPath, loopback: tuple[int, ...] | None = None) -> CodingWall:
    return CodingWall(frozen, loopback, MARKER)


# A walled process may open a terminal of its own, and no other.
TERMINAL = [
    "(allow pseudo-tty)",
    '(allow file-read* file-write* file-ioctl (literal "/dev/ptmx"))',
    "(allow file-read* file-write* file-ioctl",
    '  (require-all (regex #"^/dev/ttys[0-9]+$") (extension "com.apple.sandbox.pty")))',
]
# The rules every coding wall has, before those its frozen paths and
# loopback add.
FIRST = [
    f'(allow file-read* (literal "{MARKER}") (literal "{MARKER}.twin"))',
    f'(allow network-bind (local unix-socket (subpath "{WORK}")))',
    f'(allow network-outbound (remote unix-socket (subpath "{WORK}")))',
    f'(allow network-bind (local unix-socket (subpath "{SCRATCH}")))',
    f'(allow network-outbound (remote unix-socket (subpath "{SCRATCH}")))',
    *TERMINAL,
    # A discard moves the two folders aside, which an immutable one stops.
    f'(deny file-write-flags (literal "{WORK}"))',
    f'(deny file-write-flags (literal "{SCRATCH}"))',
]


def all_rules(
    *frozen: FrozenPath, loopback: tuple[int, ...] | None = None
) -> list[str]:
    return coding_rules(wall(*frozen, loopback=loopback), (WORK, SCRATCH)).split("\n")


def rules(*frozen: FrozenPath, loopback: tuple[int, ...] | None = None) -> list[str]:
    """The rules the frozen paths and loopback add, after those every wall has."""
    found = all_rules(*frozen, loopback=loopback)
    assert found[: len(FIRST)] == FIRST
    return found[len(FIRST) :]


def test_the_marker_its_twin_and_new_terminals_alone_are_opened_to_reads() -> None:
    reads = [line for line in all_rules() if line.startswith("(allow file-read")]
    assert reads == [FIRST[0], TERMINAL[1], TERMINAL[2]]


def test_unix_sockets_and_new_terminals_alone_are_opened() -> None:
    assert all_rules() == FIRST


@pytest.mark.parametrize("profile", sorted(PROFILES))
def test_terminal_data_is_shut_before_a_terminal_made_in_the_wall_is_opened(
    profile: Profile,
) -> None:
    # The last rule that matches decides, so the order is the meaning: the
    # base rule shuts every terminal but those the wall made, and nothing
    # after the coding rules opens a terminal again.
    found = coding_profile_text(profile, 2, coding_rules(wall(), (WORK, SCRATCH)))
    lines = found.split("\n")
    shut = lines.index(TERMINALS_SHUT)
    opened = lines.index(TERMINAL[3])
    assert shut < opened
    assert not any("ttys" in line for line in lines[opened + 1 :])


def test_a_frozen_file_and_folder_are_closed_to_writes() -> None:
    found = rules(
        FrozenPath("file", f"{WORK}/tests/test_prices.py"),
        FrozenPath("folder", f"{SCRATCH}/.save-git"),
    )
    assert found[:2] == [
        f'(deny file-write* (literal "{WORK}/tests/test_prices.py"))',
        f'(deny file-write* (subpath "{SCRATCH}/.save-git"))',
    ]


def test_each_folder_above_a_frozen_file_is_closed_to_renames_and_making() -> None:
    found = rules(
        FrozenPath("file", f"{WORK}/tests/unit/test_prices.py"),
        FrozenPath("folder", f"{SCRATCH}/venv"),
    )
    # The two folders themselves are kept by the base wall's own rules.
    assert found[2:] == [
        f'(deny file-write-create file-write-unlink (literal "{WORK}/tests"))',
        f'(deny file-write-create file-write-unlink (literal "{WORK}/tests/unit"))',
    ]


def test_a_locked_file_gets_no_rule_of_its_own_and_its_flags_are_shut() -> None:
    found = rules(
        FrozenPath("kept", f"{WORK}/tests"),
        FrozenPath("kept", f"{WORK}/tests/unit"),
        FrozenPath("locked", f"{WORK}/tests/unit/test_prices.py"),
        FrozenPath("locked", f"{WORK}/pyproject.toml"),
    )
    # The disk keeps each file. Flags are shut in the protected folder,
    # once at its top, and on the protected file outside it.
    assert found == [
        f'(deny file-write-unlink (literal "{WORK}/tests"))',
        f'(deny file-write-unlink (literal "{WORK}/tests/unit"))',
        f'(deny file-write-flags (subpath "{WORK}/tests"))',
        f'(deny file-write-flags (literal "{WORK}/pyproject.toml"))',
        f'(deny file-write-create file-write-unlink (literal "{WORK}/tests"))',
        f'(deny file-write-create file-write-unlink (literal "{WORK}/tests/unit"))',
    ]


def test_flags_stay_open_outside_the_protected_paths() -> None:
    found = rules(FrozenPath("file", f"{WORK}/pytest.ini"))
    assert not [rule for rule in found if "file-write-flags" in rule]


def test_a_kept_folder_is_closed_to_renames_and_not_to_new_files() -> None:
    assert rules(FrozenPath("kept", f"{WORK}/tests")) == [
        f'(deny file-write-unlink (literal "{WORK}/tests"))',
        f'(deny file-write-flags (subpath "{WORK}/tests"))',
    ]


def test_a_runner_name_is_refused_in_every_folder_of_the_copy_in_any_case() -> None:
    (rule,) = rules(FrozenPath("name", "conftest.py"))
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
    pattern = text.split("\n")[-1].removeprefix('(deny file-write* (regex #"')
    assert pattern == '^/made/up/a..b..c\\.d(/.*)?/[xX]$"))'


def test_a_path_with_a_quote_is_written_as_the_profile_language_reads_it() -> None:
    found = rules(FrozenPath("file", f'{WORK}/tests/say "hi"\\.py'))
    assert found[0] == (
        f'(deny file-write* (literal "{WORK}/tests/say \\"hi\\"\\\\.py"))'
    )


def test_loopback_opens_the_macs_own_addresses_and_shuts_its_ports() -> None:
    assert rules(loopback=(6006, 4317, 6006)) == [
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


def test_no_loopback_adds_no_rule_for_an_address() -> None:
    assert not any(" ip" in line for line in all_rules(FrozenPath("kept", WORK)))


@pytest.mark.parametrize("profile", list(PROFILES))
def test_the_rules_go_after_the_writes_and_before_the_store_and_protected(
    profile: Profile,
) -> None:
    added = '(deny file-write* (literal "/made/up/x"))'
    text = coding_profile_text(profile, 2, added)
    plain = profile_text(profile, 2)
    lines = text.splitlines()
    at = lines.index(added)
    state = '(deny file-read* file-write* (subpath (param "STATE")))'
    assert lines.index(state) == at + 1
    assert [line for line in lines if line != added] == plain.splitlines()
    assert lines[-1] == plain.splitlines()[-1]
