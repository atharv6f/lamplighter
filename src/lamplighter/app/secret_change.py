"""`lamplighter secrets put <name>` and `secrets remove <name>`: one secret in or out.

The app runs these, so each prints one line of JSON (`app/json_line.py`).
A value comes on standard input, never as an argument, so no process
list and no shell history holds it. Nothing printed holds any part of it.
"""

from collections.abc import Callable
from typing import BinaryIO, TextIO

from lamplighter.adapters.git_remote import GIT_TOKEN_NAME
from lamplighter.adapters.heartbeat_ping import PING_NAME, has_ping_form
from lamplighter.adapters.telegram import has_token_form
from lamplighter.app.json_line import failed, worked
from lamplighter.app.model_settings import PROVIDERS
from lamplighter.app.telegram_pair import TOKEN_NAME
from lamplighter.ports import Failure, Secret, SecretStore

# The secrets the product uses, by their names in the Keychain.
SECRET_NAMES = (*PROVIDERS, TOKEN_NAME, PING_NAME, GIT_TOKEN_NAME)
# Far past any key, token or URL these hold, so a value piped by mistake,
# such as a whole file, is refused before it reaches the Keychain.
MOST_BYTES = 4096
# A name that is not one of these is not shown back: a person who
# pasted the value where the name goes would see it printed and logged.
_BAD_NAME = f"That name is not one of the secrets: {', '.join(SECRET_NAMES)}."
# The form each secret must have, where the product checks one before use.
SECRET_FORMS: dict[str, Callable[[Secret], bool]] = {
    TOKEN_NAME: has_token_form,
    PING_NAME: has_ping_form,
}


def change_secret(
    action: str,
    name: str,
    secrets: SecretStore,
    given: BinaryIO,
    out: TextIO,
    err: TextIO,
) -> int:
    """Run `put`, with the value from `given`, or `remove`; give the exit code."""
    if action == "put":
        # One byte past the most, so a value too long is seen as too long.
        return put_secret(name, given.read(MOST_BYTES + 1), secrets, out, err)
    return remove_secret(name, secrets, out, err)


def put_secret(
    name: str, given: bytes, secrets: SecretStore, out: TextIO, err: TextIO
) -> int:
    """Save one value from standard input under `name`, and give the exit code.

    One line break at the end, as a pipe or `echo` adds, is not part of it.
    """
    if name not in SECRET_NAMES:
        return _refused(out, err, "bad_name", _BAD_NAME)
    value = _value(name, given)
    if isinstance(value, str):
        return _refused(out, err, "bad_value", value)
    saved = secrets.put(name, value)
    if isinstance(saved, Failure):
        return _refused(out, err, "keychain_refused", saved.message)
    out.write(worked({"name": name}))
    return 0


def remove_secret(name: str, secrets: SecretStore, out: TextIO, err: TextIO) -> int:
    """Delete the value saved under `name`, and give the exit code.

    A name with no value is not a failure: the secret is gone either way.
    """
    if name not in SECRET_NAMES:
        return _refused(out, err, "bad_name", _BAD_NAME)
    removed = secrets.remove(name)
    if isinstance(removed, Failure):
        return _refused(out, err, "keychain_refused", removed.message)
    out.write(worked({"name": name}))
    return 0


def _value(name: str, given: bytes) -> Secret | str:
    # The secret, or the line that says why the value is refused. The line
    # names the secret, never what was given.
    if len(given) > MOST_BYTES:
        return f"The value for {name} is longer than {MOST_BYTES} bytes."
    try:
        text = given.decode("utf-8")
    except UnicodeDecodeError:
        return f"The value for {name} is not text."
    text = text.removesuffix("\n").removesuffix("\r")
    if not text or any(character.isspace() for character in text):
        return f"The value for {name} is empty or holds a space or a line break."
    value = Secret(name, text)
    form = SECRET_FORMS.get(name)
    if form is not None and not form(value):
        return f"The value for {name} is not in the form that secret has."
    return value


def _refused(out: TextIO, err: TextIO, reason: str, why: str) -> int:
    err.write(f"{why}\n")
    out.write(failed(reason, why))
    return 1
