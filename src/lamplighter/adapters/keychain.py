"""Secrets read from the macOS Keychain by its `security` program. A SecretStore."""

import os
import re
import subprocess
from dataclasses import dataclass, field

from lamplighter.ports import NAME_PATTERN, Failure, FailureKind, Secret

_SOURCE = "SecretStore/keychain"
_SECONDS = 10
_LONGEST = 4_096
_ONE_LINE = re.compile(rf"[\x21-\x7e]{{1,{_LONGEST}}}")
_HEX = re.compile(r"(?:[0-9a-f]{2})+")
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
    """Reads one generic password of the service per name. Satisfies SecretStore.

    `keychain` is for tests only: a throwaway keychain in place of the
    default one.
    """

    def __init__(
        self,
        service: str = "lamplighter",
        keychain: str | None = None,
    ) -> None:
        """Read items of `service`, from the default keychain or `keychain`."""
        self._service = service
        self._keychain = keychain

    def get(self, name: str) -> Secret | Failure:
        """Give the item `service/name`, read as one line of printable ASCII."""
        if not NAME_PATTERN.fullmatch(name):
            return _failed("invalid_input", f"{name!r} is not a secret's name.")
        item = f"{self._service}/{name}"
        ran = self._run(name)
        if isinstance(ran, Failure):
            return ran
        if ran.code == _NOT_FOUND:
            return _failed(
                "needs_user",
                f"There is no Keychain item {item}. Add it with the command in the"
                " README.",
            )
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

    def _run(self, name: str) -> _Ran | Failure:
        place = [] if self._keychain is None else [self._keychain]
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
                [
                    "/usr/bin/security",
                    "find-generic-password",
                    "-s",
                    self._service,
                    "-a",
                    name,
                    "-w",
                    *place,
                ],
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
            )
        except FileNotFoundError:
            return _failed("unavailable", "This machine has no /usr/bin/security.")
        return _Ran(done.returncode, done.stdout)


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
            " with the command in the README.",
        )
    return Secret(name, value)


def _failed(kind: FailureKind, message: str) -> Failure:
    return Failure(kind=kind, effect="none", message=message, source=_SOURCE)
