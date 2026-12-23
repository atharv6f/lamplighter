"""The promises of the secret store, checked on every adapter of it."""

import subprocess
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from lamplighter.adapters import FakeSecrets, KeychainSecrets
from lamplighter.ports import Failure, Secret, SecretStore, is_missing

# A made-up value, of the shape of a key, that no real store holds.
MADE_UP = "made-up-key-0123456789-abcdefghij"


def fake() -> SecretStore:
    return FakeSecrets({"made_up": MADE_UP})


def throwaway_keychain(folder: Path) -> Iterator[SecretStore]:
    """A keychain of its own in `folder`, with the made-up item, deleted after."""
    path = str(folder / "made-up.keychain-db")
    security = "/usr/bin/security"
    subprocess.run([security, "create-keychain", "-p", "made-up", path], check=True)
    try:
        subprocess.run([security, "unlock-keychain", "-p", "made-up", path], check=True)
        add = [security, "add-generic-password", "-s", "lamplighter", "-a", "made_up"]
        subprocess.run([*add, "-w", MADE_UP, path], check=True)
        yield KeychainSecrets(keychain=path)
    finally:
        subprocess.run([security, "delete-keychain", path], check=False)


STORES: dict[str, Callable[[Path], Iterator[SecretStore]]] = {
    "fake": lambda folder: iter([fake()]),
    "keychain": throwaway_keychain,
}


@pytest.fixture(
    params=[
        pytest.param(STORES["fake"], id="fake"),
        # The real Keychain is on macOS alone.
        pytest.param(STORES["keychain"], id="keychain", marks=pytest.mark.sandbox),
    ]
)
def store(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[SecretStore]:
    yield from request.param(tmp_path)


def test_a_saved_name_gives_a_secret_whose_value_is_revealed(
    store: SecretStore,
) -> None:
    found = store.get("made_up")
    assert isinstance(found, Secret)
    assert (found.name, found.reveal()) == ("made_up", MADE_UP)


def test_a_missing_name_needs_you_and_says_no_part_of_any_value(
    store: SecretStore,
) -> None:
    missing = store.get("not_there")
    assert isinstance(missing, Failure) and missing.kind == "needs_user"
    assert is_missing(missing)
    for piece in (MADE_UP, MADE_UP[:8], MADE_UP[-8:]):
        assert piece not in repr(missing)


@pytest.mark.parametrize(
    "name", ["", "Made_up", "1made", "made-up", "made up", "m" * 65, "made_up\n"]
)
def test_a_name_that_breaks_the_pattern_is_invalid(
    store: SecretStore, name: str
) -> None:
    refused = store.get(name)
    assert isinstance(refused, Failure) and refused.kind == "invalid_input"


def test_the_longest_name_is_allowed(store: SecretStore) -> None:
    found = store.get("m" * 64)
    assert isinstance(found, Failure) and found.kind == "needs_user"


def test_the_repr_of_a_secret_holds_no_part_of_the_value(store: SecretStore) -> None:
    found = store.get("made_up")
    assert isinstance(found, Secret)
    for shown in (repr(found), str(found), f"{found}", f"{found:>40}"):
        assert shown.strip() == "<secret made_up>"


def test_a_saved_value_is_given_back_in_place_of_the_one_before(
    store: SecretStore,
) -> None:
    for value in ("made-up-first-value", "made-up-second-value"):
        assert store.put("made_up_new", Secret("made_up_new", value)) is None
        found = store.get("made_up_new")
        assert isinstance(found, Secret) and found.reveal() == value
    assert store.get("made_up") is not None
    kept = store.get("made_up")
    assert isinstance(kept, Secret) and kept.reveal() == MADE_UP


def test_a_removed_value_is_gone_and_removing_it_again_is_fine(
    store: SecretStore,
) -> None:
    assert store.remove("made_up") is None
    gone = store.get("made_up")
    assert isinstance(gone, Failure) and gone.kind == "needs_user"
    assert store.remove("made_up") is None


# Only the real Keychain can be locked: the fake has no lock to test.
@pytest.mark.sandbox
def test_a_remove_of_a_locked_keychain_gives_none_only_when_the_value_is_gone(
    tmp_path: Path,
) -> None:
    security = "/usr/bin/security"
    for store in throwaway_keychain(tmp_path):
        path = str(tmp_path / "made-up.keychain-db")
        subprocess.run([security, "lock-keychain", path], check=True)
        removed = store.remove("made_up")
        subprocess.run([security, "unlock-keychain", "-p", "made-up", path], check=True)
        left = store.get("made_up")
        assert (removed is None) == isinstance(left, Failure), (removed, left)
        assert MADE_UP not in repr(removed)


@pytest.mark.parametrize("name", ["", "Made_up", "made-up", "made_up\n", "m" * 65])
def test_a_name_that_breaks_the_pattern_is_neither_saved_nor_removed(
    store: SecretStore, name: str
) -> None:
    saved = store.put(name, Secret(name, MADE_UP))
    assert isinstance(saved, Failure) and saved.kind == "invalid_input"
    removed = store.remove(name)
    assert isinstance(removed, Failure) and removed.kind == "invalid_input"
    for piece in (MADE_UP, MADE_UP[:8], MADE_UP[-8:]):
        assert piece not in repr(saved)
