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

from lamplighter.adapters import KeychainSecrets, keychain
from lamplighter.ports import Failure, Secret

VALUE = "made-up-keychain-value-0123456789"
PIECES = (VALUE, VALUE[:10], VALUE[-10:])


def swapped(monkeypatch: pytest.MonkeyPatch, path: Path) -> None:
    """Start `path` wherever the adapter starts `/usr/bin/security`."""
    real = subprocess.run

    def run(
        command: Sequence[str],
        *,
        input: bytes | None = None,
        capture_output: bool,
        timeout: float,
        env: dict[str, str],
        check: bool,
    ) -> subprocess.CompletedProcess[bytes]:
        assert command[0] == "/usr/bin/security", command
        return real(
            [str(path), *command[1:]],
            input=input,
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
    names = tmp_path / "names"
    body = f'printf "%s|" "$@" > {said}; printf "%s|" "$PATH" "$LC_ALL" >> {said}'
    body += f"; env | cut -d= -f1 > {names}; printf '%s\\n' '{VALUE}'"
    with caplog.at_level(logging.DEBUG):
        program(monkeypatch, tmp_path, body)
        made = KeychainSecrets(keychain="made.db")
        assert isinstance(made.get("anthropic"), Secret)
    assert said.read_text().split("|") == [
        "find-generic-password",
        "-s",
        "lamplighter",
        "-a",
        "anthropic",
        "-w",
        "made.db",
        "/usr/bin:/bin",
        "C",
        "",
    ]
    # The shell sets PWD, and on a Mac, where it is bash, SHLVL and the
    # path of `env` in `_` too.
    shell_own = {"PWD", "SHLVL", "_"}
    given = set(names.read_text().split()) - shell_own
    assert given == {"HOME", "USER", "PATH", "LC_ALL"}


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


class Written:
    """A made-up `security` whose `-i` keeps its line, and whose read gives `back`."""

    def __init__(
        self, folder: Path, monkeypatch: pytest.MonkeyPatch, code: int = 0
    ) -> None:
        self.arguments = folder / "arguments"
        self.line = folder / "line"
        self.back = folder / "back"
        self.back.write_text(VALUE + "\n")
        program(
            monkeypatch,
            folder,
            f'if [ "$1" = "-i" ]; then printf "%s|" "$@" > {self.arguments};'
            f" cat > {self.line}; exit {code}; fi; cat {self.back}",
        )


def put_logged(
    caplog: pytest.LogCaptureFixture, value: str, keychain: str | None = None
) -> None | Failure:
    with caplog.at_level(logging.DEBUG):
        saved = KeychainSecrets(keychain=keychain).put(
            "anthropic", Secret("anthropic", value)
        )
    for piece in PIECES:
        assert piece not in caplog.text
        assert piece not in repr(saved)
    return saved


def test_a_put_writes_one_line_on_standard_input_and_reads_it_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    written = Written(tmp_path, monkeypatch)
    assert put_logged(caplog, VALUE) is None
    assert written.arguments.read_text() == "-i|"
    assert written.line.read_text() == (
        f"add-generic-password -U -s lamplighter -a anthropic -w {VALUE}\n"
    )


def test_a_throwaway_keychain_ends_the_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    written = Written(tmp_path, monkeypatch)
    assert put_logged(caplog, VALUE, keychain="made.db") is None
    assert written.line.read_text().endswith(f" -w {VALUE} made.db\n")
    assert KeychainSecrets(keychain="made.db").remove("anthropic") is None
    assert written.line.read_text() == (
        "delete-generic-password -s lamplighter -a anthropic made.db\n"
    )


def test_a_value_read_back_as_another_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    written = Written(tmp_path, monkeypatch)
    written.back.write_text(VALUE[:-1] + "\n")
    saved = put_logged(caplog, VALUE)
    assert isinstance(saved, Failure)
    assert (saved.kind, saved.effect) == ("unavailable", "unknown")
    assert saved.message == (
        "The Keychain item lamplighter/anthropic did not read back as it was written."
    )


def test_a_value_that_cannot_be_read_back_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    written = Written(tmp_path, monkeypatch)
    written.back.unlink()
    saved = put_logged(caplog, VALUE)
    assert isinstance(saved, Failure)
    assert (saved.kind, saved.effect) == ("unavailable", "unknown")


@pytest.mark.parametrize("code", [36, 51, 128])
def test_a_remove_from_a_locked_keychain_needs_you(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: int
) -> None:
    Written(tmp_path, monkeypatch, code)
    gone = KeychainSecrets().remove("anthropic")
    assert isinstance(gone, Failure) and gone.kind == "needs_user"
    assert gone.effect == "none"


@pytest.mark.parametrize(
    ("code", "kind", "says"),
    [
        (36, "needs_user", "The Keychain is locked, or refused to change"),
        (128, "needs_user", "The Keychain is locked, or refused to change"),
        (44, "unavailable", "could not change lamplighter/anthropic (exit 44)."),
        (1, "unavailable", "could not change lamplighter/anthropic (exit 1)."),
    ],
)
def test_each_exit_of_a_put_gives_its_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    code: int,
    kind: str,
    says: str,
) -> None:
    Written(tmp_path, monkeypatch, code)
    saved = put_logged(caplog, VALUE)
    assert isinstance(saved, Failure) and saved.kind == kind
    assert says in saved.message and saved.effect == "none"


@pytest.mark.parametrize(("code", "removed"), [(0, True), (44, True), (1, False)])
def test_a_remove_of_an_item_not_there_is_fine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: int, removed: bool
) -> None:
    written = Written(tmp_path, monkeypatch, code)
    gone = KeychainSecrets().remove("anthropic")
    assert (gone is None) == removed
    assert written.line.read_text() == (
        "delete-generic-password -s lamplighter -a anthropic\n"
    )


@pytest.mark.parametrize(
    "value",
    [
        "made up",
        'made"up',
        "made'up",
        "made\\up",
        "caf\u00e9",
        "6d6164652d7570",
        "",
        "m" * 4_097,
        "m" * 4_040,
    ],
    ids=[
        "space",
        "double quote",
        "single quote",
        "backslash",
        "not ascii",
        "hex",
        "empty",
        "longer than get reads",
        "line too long",
    ],
)
def test_a_value_the_line_cannot_carry_runs_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    value: str,
) -> None:
    written = Written(tmp_path, monkeypatch)
    saved = put_logged(caplog, value)
    assert isinstance(saved, Failure) and saved.kind == "invalid_input"
    assert not written.line.exists()


def test_the_longest_line_security_reads_is_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    written = Written(tmp_path, monkeypatch)
    value = "m" * 4_039
    written.back.write_text(value + "\n")
    assert put_logged(caplog, value) is None
    assert len(written.line.read_bytes()) == 4_095


def test_a_put_with_no_answer_in_time_may_have_saved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    program(monkeypatch, tmp_path, "exec sleep 30")
    saved = put_logged(caplog, VALUE)
    assert isinstance(saved, Failure)
    assert (saved.kind, saved.effect) == ("needs_user", "unknown")


def test_a_put_or_remove_of_a_name_that_breaks_the_pattern_runs_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    written = Written(tmp_path, monkeypatch)
    store = KeychainSecrets()
    saved = store.put("Made_up", Secret("Made_up", VALUE))
    removed = store.remove("Made_up")
    for refused in (saved, removed):
        assert isinstance(refused, Failure) and refused.kind == "invalid_input"
    assert not written.line.exists()


def test_all_items_of_the_service_go_one_by_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = tmp_path / "asked"
    # Three items, then none.
    program(
        monkeypatch,
        tmp_path,
        f"cat >> {asked}; [ $(wc -l < {asked}) -gt 3 ] && exit 44; exit 0",
    )
    assert KeychainSecrets().remove_all() is None
    line = "delete-generic-password -s lamplighter\n"
    assert asked.read_text() == line * 4


@pytest.mark.parametrize(
    ("code", "says"), [(36, "is locked"), (1, "exit 1"), (0, "went on finding")]
)
def test_items_that_do_not_go_are_a_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: int, says: str
) -> None:
    monkeypatch.setattr(keychain, "_MOST_ITEMS", 3)
    Written(tmp_path, monkeypatch, code)
    gone = KeychainSecrets().remove_all()
    assert isinstance(gone, Failure) and says in gone.message
