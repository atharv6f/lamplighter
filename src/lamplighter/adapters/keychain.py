"""Secrets kept in the macOS Keychain by its `security` program. A SecretStore."""

import hmac
import os
import re
import subprocess
from dataclasses import dataclass, field, replace

from lamplighter.ports import (
    MISSING,
    NAME_PATTERN,
    Failure,
    FailureEffect,
    FailureKind,
    Secret,
)

_SOURCE = "SecretStore/keychain"
_SECONDS = 10
_LONGEST = 4_096
_ONE_LINE = re.compile(rf"[\x21-\x7e]{{1,{_LONGEST}}}")
_HEX = re.compile(r"(?:[0-9a-f]{2})+")
# `security -i` splits its line on spaces and gives quotes and a backslash
# a meaning, so a word of the line holds none of them.
_PLAIN_WORD = re.compile(r"[\x21\x23-\x26\x28-\x5b\x5d-\x7e]+")
# The most of one line that `security -i` keeps, newline included: its
# `readline()` reads into a buffer of 4,096 bytes.
_LONGEST_LINE = 4_095
# Far more items than anybody has keys and sign-ins.
_MOST_ITEMS = 1_000
# `security` exits with the low byte of the error's OSStatus, whose names
# are in Apple's SecBase.h: errSecItemNotFound (-25300) gives 44,
# errSecInteractionNotAllowed (-25308) gives 36, errSecAuthFailed (-25293)
# gives 51, and errSecUserCanceled (-128) gives 128.
_NOT_FOUND = 44
_LOCKED_OR_REFUSED = frozenset({36, 51, 128})


@dataclass(frozen=True, slots=True)
class _Ran:
    # Only the exit code and the output, so no object that holds both
    # streams, which Python prints in its repr, is ever kept. The output is
    # the value, so its repr leaves it out.
    code: int
    output: bytes = field(repr=False)


class KeychainSecrets:
    """Keeps one generic password of the service per name. Satisfies SecretStore.

    `keychain` is for tests only: a throwaway keychain in place of the
    default one.
    """

    def __init__(
        self,
        service: str = "lamplighter-handtest",
        keychain: str | None = None,
    ) -> None:
        """Keep items of `service`, in the default keychain or `keychain`."""
        self._service = service
        self._keychain = keychain

    def get(self, name: str) -> Secret | Failure:
        """Give the item `service/name`, read as one line of printable ASCII."""
        if not NAME_PATTERN.fullmatch(name):
            return _failed("invalid_input", f"{name!r} is not a secret's name.")
        item = f"{self._service}/{name}"
        ran = self._run(
            ["find-generic-password", *self._item(name), "-w", *self._place()]
        )
        if isinstance(ran, Failure):
            return ran
        if ran.code == _NOT_FOUND:
            missing = _failed(
                "needs_user",
                f"There is no Keychain item {item}. Add it in the app's settings, or"
                " with the command in the README.",
            )
            return replace(missing, detail=MISSING)
        if ran.code in _LOCKED_OR_REFUSED:
            return _failed(
                "needs_user",
                f"The Keychain is locked, or refused to give {item}. Unlock it and"
                " try again.",
            )
        if ran.code != 0:
            return _failed(
                "unavailable", f"The Keychain could not be read (exit {ran.code})."
            )
        return _read(name, item, ran.output)

    def put(self, name: str, value: Secret) -> None | Failure:
        """Save `value` as the item `service/name`, then read it back.

        The value goes to `security` on its standard input, never in its
        arguments, where any process could see it in a process list.
        """
        if not NAME_PATTERN.fullmatch(name):
            return _failed("invalid_input", f"{name!r} is not a secret's name.")
        item = f"{self._service}/{name}"
        # What `get` would not give back as it is cannot be checked after.
        revealed = value.reveal()
        if not _ONE_LINE.fullmatch(revealed) or _HEX.fullmatch(revealed):
            return _failed(
                "invalid_input",
                f"The value for {item} is not one line of text that the Keychain"
                " gives back as it is.",
            )
        words = ["add-generic-password", "-U", *self._item(name), "-w"]
        ran = self._one_command(item, [*words, revealed, *self._place()])
        if isinstance(ran, Failure):
            return ran
        if ran != 0:
            return _not_written(item, ran)
        found = self.get(name)
        if isinstance(found, Secret) and hmac.compare_digest(found.reveal(), revealed):
            return None
        return _failed(
            "unavailable",
            f"The Keychain item {item} did not read back as it was written.",
            "unknown",
        )

    def remove(self, name: str) -> None | Failure:
        """Delete the item `service/name`. An item not there is not a failure."""
        if not NAME_PATTERN.fullmatch(name):
            return _failed("invalid_input", f"{name!r} is not a secret's name.")
        item = f"{self._service}/{name}"
        words = ["delete-generic-password", *self._item(name), *self._place()]
        ran = self._one_command(item, words)
        if isinstance(ran, Failure):
            return ran
        if ran in (0, _NOT_FOUND):
            return None
        return _not_written(item, ran)

    def remove_all(self) -> None | Failure:
        """Delete every item of the service, whatever its name."""
        words = ["delete-generic-password", "-s", self._service, *self._place()]
        # Each run deletes one item, so the last one finds none.
        for _ in range(_MOST_ITEMS):
            ran = self._one_command(self._service, words)
            if isinstance(ran, Failure):
                return ran
            if ran == _NOT_FOUND:
                return None
            if ran != 0:
                return _not_written(self._service, ran)
        return _failed(
            "unavailable", f"The Keychain went on finding items of {self._service}."
        )

    def _item(self, name: str) -> list[str]:
        return ["-s", self._service, "-a", name]

    def _place(self) -> list[str]:
        return [] if self._keychain is None else [self._keychain]

    def _one_command(self, item: str, words: list[str]) -> int | Failure:
        """Run one command of `security -i`, given on its standard input.

        It gives the command's exit status. `security -i` has no command to
        quit: it ends when its input closes, with the status of its last
        command, so one line makes the exit that command's.
        """
        if not all(_PLAIN_WORD.fullmatch(word) for word in words):
            return _failed(
                "invalid_input", f"The Keychain line for {item} cannot be one line."
            )
        line = (" ".join(words) + "\n").encode("ascii")
        if len(line) > _LONGEST_LINE:
            return _failed(
                "invalid_input",
                f"The Keychain line for {item} is {len(line)} bytes, over the"
                f" {_LONGEST_LINE} that `security` reads.",
            )
        # A write that gave no answer in time may have happened.
        ran = self._run(["-i"], line, late="unknown")
        return ran if isinstance(ran, Failure) else ran.code

    def _run(
        self,
        arguments: list[str],
        line: bytes | None = None,
        late: FailureEffect = "none",
    ) -> _Ran | Failure:
        """Run `security` with `arguments`, and `line` on its standard input.

        `late` is the effect of a run that gave no answer in time.
        """
        environment = {
            "HOME": os.environ.get("HOME", ""),
            "USER": os.environ.get("USER", ""),
            "PATH": "/usr/bin:/bin",
            "LC_ALL": "C",
        }
        try:
            # The program is written here, not passed in, so no other program
            # can be put in its place.
            done = subprocess.run(
                ["/usr/bin/security", *arguments],
                input=line,
                capture_output=True,
                timeout=_SECONDS,
                env=environment,
                check=False,
            )
        except subprocess.TimeoutExpired:
            # The exception holds the output, so it goes no further.
            return _failed(
                "needs_user",
                f"The Keychain did not answer in {_SECONDS} seconds. It may be"
                " asking you something on screen.",
                late,
            )
        except FileNotFoundError:
            return _failed("unavailable", "This machine has no /usr/bin/security.")
        return _Ran(done.returncode, done.stdout)


def _not_written(item: str, code: int) -> Failure:
    if code in _LOCKED_OR_REFUSED:
        return _failed(
            "needs_user",
            f"The Keychain is locked, or refused to change {item}. Unlock it and"
            " try again.",
        )
    return _failed(
        "unavailable", f"The Keychain could not change {item} (exit {code})."
    )


def _read(name: str, item: str, output: bytes) -> Secret | Failure:
    text = output.decode("ascii", errors="replace")
    value = text[:-1] if text.endswith("\n") else None
    if value is None or not _ONE_LINE.fullmatch(value):
        return _failed(
            "unavailable", f"The Keychain item {item} is not one line of text."
        )
    if _HEX.fullmatch(value):
        # `security` prints a value with a byte it cannot show as hex, and no
        # key of today is all hex.
        return _failed(
            "needs_user",
            f"The Keychain item {item} holds bytes that are not text. Add it again"
            " in the app's settings, or with the command in the README.",
        )
    return Secret(name, value)


def _failed(kind: FailureKind, message: str, effect: FailureEffect = "none") -> Failure:
    return Failure(kind=kind, effect=effect, message=message, source=_SOURCE)
