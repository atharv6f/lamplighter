"""The Keychain adapter on made-up programs in place of `security`.

Each program prints or exits as `security` would. The adapter names
`/usr/bin/security` in its code, so the tests swap the program at the call
that starts it. After each case, neither the answer nor the captured logs
hold any part of the made-up value.
"""

import logging
import stat
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest

from lamplighter.adapters import KeychainSecrets
from lamplighter.ports import Failure, Secret

VALUE = "made-up-keychain-value-0123456789"
PIECES = (VALUE, VALUE[:10], VALUE[-10:])


def swapped(monkeypatch: pytest.MonkeyPatch, path: Path) -> None:
    """Start `path` wherever the adapter starts `/usr/bin/security`."""
    real = subprocess.run

    def run(
        command: Sequence[str],
        *,
        capture_output: bool,
        timeout: float,
        env: dict[str, str],
        check: bool,
    ) -> subprocess.CompletedProcess[bytes]:
        assert command[0] == "/usr/bin/security", command
        return real(
            [str(path), *command[1:]],
            capture_output=capture_output,
            timeout=timeout,
            env=env,
            check=check,
        )

    monkeypatch.setattr(subprocess, "run", run)


def program(monkeypatch: pytest.MonkeyPatch, folder: Path, body: str) -> None:
    """Put a made-up `security` that runs `body` in place of the real one."""
    path = folder / "security"
    path.write_text(f"#!/bin/sh\n{body}\n")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    swapped(monkeypatch, path)


def got(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    body: str,
) -> Secret | Failure:
    program(monkeypatch, tmp_path, body)
    with caplog.at_level(logging.DEBUG):
        found = KeychainSecrets().get("anthropic")
    for piece in PIECES:
        assert piece not in caplog.text
        if isinstance(found, Failure):
            assert piece not in repr(found)
    return found


def test_one_line_of_text_is_the_secret(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    found = got(tmp_path, monkeypatch, caplog, f"printf '%s\\n' '{VALUE}'")
    assert isinstance(found, Secret)
    assert (found.name, found.reveal()) == ("anthropic", VALUE)


def test_it_asks_for_the_item_of_the_service_by_name_with_no_shell(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    said = tmp_path / "said"
    body = f'printf "%s|" "$@" > {said}; printf "%s|" "$PATH" "$LC_ALL" >> {said}'
    body += f"; env | wc -l >> {said}; printf '%s\\n' '{VALUE}'"
    with caplog.at_level(logging.DEBUG):
        program(monkeypatch, tmp_path, body)
        made = KeychainSecrets(keychain="made.db")
        assert isinstance(made.get("anthropic"), Secret)
    words, count = said.read_text().rsplit("|", 1)
    assert words.split("|") == [
        "find-generic-password",
        "-s",
        "lamplighter",
        "-a",
        "anthropic",
        "-w",
        "made.db",
        "/usr/bin:/bin",
        "C",
    ]
    # HOME, USER, PATH and LC_ALL, and the PWD the shell itself sets.
    assert int(count) <= 5


@pytest.mark.parametrize(
    ("body", "kind", "says"),
    [
        ("exit 44", "needs_user", "There is no Keychain item lamplighter/anthropic."),
        ("exit 36", "needs_user", "The Keychain is locked, or refused"),
        ("exit 51", "needs_user", "The Keychain is locked, or refused"),
        ("exit 128", "needs_user", "The Keychain is locked, or refused"),
        ("exit 1", "unavailable", "The Keychain could not be read (exit 1)."),
        (f"printf '%s' '{VALUE}'", "unavailable", "is not one line of text."),
        (f"printf '%s\\n\\n' '{VALUE}'", "unavailable", "is not one line of text."),
        ("printf 'made up\\n'", "unavailable", "is not one line of text."),
        ("printf '\\n'", "unavailable", "is not one line of text."),
        ("printf 'caf\\303\\251\\n'", "unavailable", "is not one line of text."),
        ("printf '%04097d\\n' 0", "unavailable", "is not one line of text."),
        ("printf '6d6164652d7570\\n'", "needs_user", "holds bytes that are not text"),
        (f"printf '%s\\n' '{VALUE}' >&2; exit 44", "needs_user", "There is no"),
    ],
    ids=[
        "no item",
        "interaction not allowed",
        "auth failed",
        "user cancelled",
        "another exit",
        "no newline",
        "two newlines",
        "a space",
        "empty",
        "not ascii",
        "too long",
        "hex",
        "a value on the error stream",
    ],
)
def test_each_answer_of_the_program_gives_its_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    body: str,
    kind: str,
    says: str,
) -> None:
    found = got(tmp_path, monkeypatch, caplog, body)
    assert isinstance(found, Failure) and found.kind == kind, found
    assert says in found.message


def test_the_longest_value_is_allowed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    found = got(tmp_path, monkeypatch, caplog, "printf '%04095dx\\n' 0")
    assert isinstance(found, Secret) and len(found.reveal()) == 4_096


def test_a_program_that_does_not_answer_is_killed_and_needs_you(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    found = got(
        tmp_path, monkeypatch, caplog, f"printf '%s\\n' '{VALUE}'; exec sleep 30"
    )
    assert isinstance(found, Failure) and found.kind == "needs_user"
    assert found.message == (
        "The Keychain did not answer in 10 seconds. It may be asking you"
        " something on screen."
    )


def test_a_missing_program_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    swapped(monkeypatch, tmp_path / "none")
    found = KeychainSecrets().get("anthropic")
    assert isinstance(found, Failure) and found.kind == "unavailable"
    assert found.message == "This machine has no /usr/bin/security."


def test_a_name_that_breaks_the_pattern_runs_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = tmp_path / "ran"
    program(monkeypatch, tmp_path, f"touch {ran}")
    found = KeychainSecrets().get("Not A Name")
    assert isinstance(found, Failure) and found.kind == "invalid_input"
    assert not ran.exists()
