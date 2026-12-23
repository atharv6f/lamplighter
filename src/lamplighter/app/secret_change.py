"""`lamplighter secrets put`, `put-at` and `remove`: one secret in or out.

The app runs these, so each prints one line of JSON (`app/json_line.py`).
A value comes on standard input, never as an argument, so no process
list and no shell history holds it. Nothing printed holds any part of it.
"""

from collections.abc import Callable
from typing import BinaryIO, TextIO

from lamplighter.adapters.heartbeat_ping import PING_NAME, has_ping_form
from lamplighter.adapters.responses import CHATGPT
from lamplighter.adapters.telegram import has_token_form
from lamplighter.app.accounts import (
    Account,
    account_at,
    account_of,
    forget_account,
    is_account_name,
    read_accounts,
    save_account,
)
from lamplighter.app.json_line import failed, worked
from lamplighter.app.model_settings import PROVIDERS
from lamplighter.app.other_providers import other_providers
from lamplighter.app.telegram_pair import TOKEN_NAME
from lamplighter.ports import Failure, Secret, SecretStore

# The secrets the product uses, by their names in the Keychain, beside the
# key of each account you add.
SECRET_NAMES = (*PROVIDERS, TOKEN_NAME, PING_NAME)
# Those you put and remove here. The sign-in to your ChatGPT plan is no text
# you have: `lamplighter chatgpt` makes it and ends it.
PUT_NAMES = tuple(name for name in SECRET_NAMES if name != CHATGPT.name)
# The token git pushed with before the GitHub connection's own did. Nothing
# reads or saves it now, but one still in your Keychain works at GitHub: it is
# scrubbed as before, and `secrets remove` takes it out.
OLD_GIT_TOKEN = "github_git"
# Far past any key, token or URL these hold, so a value piped by mistake,
# such as a whole file, is refused before it reaches the Keychain.
MOST_BYTES = 4096
# What is kept for an account that takes no key. A saved value is scrubbed
# from every text, so this is none that a text would hold by chance.
NO_KEY = b"lamplighter-no-api-key"
# A key with no digit is a word, such as `ollama`, unless it is this long.
_LONGER_THAN_A_WORD = 16
_SHORTEST_KEY = 6
# A name that is not one of these is not shown back: a person who
# pasted the value where the name goes would see it printed and logged.
_BAD_NAME = (
    f"That name is not one of the secrets: {', '.join(PUT_NAMES)}, or a provider's."
)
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
    """Run `put` or `put-at`, with the value from `given`, or `remove`.

    For `put-at`, `name` is the address of the account the key is for. Gives
    the exit code.
    """
    if action == "remove":
        return remove_secret(name, secrets, out, err)
    # One byte past the most, so a value too long is seen as too long.
    value = given.read(MOST_BYTES + 1)
    if action == "put-at":
        return put_key_at(name, value, secrets, out, err)
    return put_secret(name, value, secrets, out, err)


def put_key_at(
    address: str, given: bytes, secrets: SecretStore, out: TextIO, err: TextIO
) -> int:
    """Save the key of the account at `address`, and print the name it got.

    A server of your own may take no key, so none may be given. The Keychain
    keeps no empty value, and `NO_KEY` stands for it.
    """
    account = account_at(address)
    if isinstance(account, str):
        return _refused(out, err, "bad_address", account)
    key = given.strip()
    if key and _is_word(key):
        why = (
            "That's too short for an API key. Leave it empty if the server needs none."
        )
        return _refused(out, err, "bad_value", why)
    return _put(account.name, key or NO_KEY, secrets, out, err, account)


def stands_for_none(key: Secret | None) -> bool:
    """Say whether what is held for an account says that it was added without a key."""
    return key is not None and key.reveal().encode() == NO_KEY


def put_secret(
    name: str, given: bytes, secrets: SecretStore, out: TextIO, err: TextIO
) -> int:
    """Save one value from standard input under `name`, and give the exit code.

    One line break at the end, as a pipe or `echo` adds, is not part of it.
    """
    if name in PUT_NAMES:
        return _put(name, given, secrets, out, err, None)
    account = _account(name, secrets)
    if account is None:
        return _refused(out, err, "bad_name", _BAD_NAME)
    if _is_word(given.strip()):
        return _refused(out, err, "bad_value", "That's too short for an API key.")
    return _put(name, given, secrets, out, err, account)


def _is_word(key: bytes) -> bool:
    """Say whether a key is too plain to save.

    Every saved value is scrubbed from the chats and the logs, so a key of
    `none` or `ollama`, as people type for a server that takes any, would take
    that word out of all of them.
    """
    has_digit = any(byte in b"0123456789" for byte in key)
    return len(key) < (_SHORTEST_KEY if has_digit else _LONGER_THAN_A_WORD)


def _account(name: str, secrets: SecretStore) -> Account | None:
    """Give the account of this name: at a provider on the list, or added before."""
    known = other_providers().get(name)
    if known is not None:
        return account_of(name, known.address)
    if not is_account_name(name):
        return None
    address = read_accounts(secrets).get(name)
    return None if address is None else account_of(name, address)


def _put(
    name: str,
    given: bytes,
    secrets: SecretStore,
    out: TextIO,
    err: TextIO,
    account: Account | None,
) -> int:
    value = _value(name, given)
    if isinstance(value, str):
        return _refused(out, err, "bad_value", value)
    # Where the key goes is saved first: a key with no address is never sent.
    placed = None if account is None else save_account(account, secrets)
    saved = placed or secrets.put(name, value)
    if isinstance(saved, Failure):
        return _refused(out, err, "keychain_refused", saved.message)
    out.write(worked({"name": name}))
    return 0


def remove_secret(name: str, secrets: SecretStore, out: TextIO, err: TextIO) -> int:
    """Delete the value saved under `name`, and give the exit code.

    A name with no value is not a failure: the secret is gone either way.
    """
    known = name in PUT_NAMES or name == OLD_GIT_TOKEN
    if not known and not is_account_name(name):
        return _refused(out, err, "bad_name", _BAD_NAME)
    removed = secrets.remove(name)
    if removed is None and is_account_name(name):
        removed = forget_account(name, secrets)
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
