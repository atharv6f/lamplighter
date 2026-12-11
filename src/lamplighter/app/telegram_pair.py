"""The `telegram pair` command: tells the service which Telegram account is yours."""

import dataclasses
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from lamplighter.adapters.telegram import Account, NoCode, PairingBot, has_token_form
from lamplighter.app.config import Instance, command_of
from lamplighter.app.owner import Owner, read_owner, write_owner, zone_of
from lamplighter.app.single_instance import lock_store
from lamplighter.app.trial_secrets import keychain_service
from lamplighter.ports import Failure, Secret, SecretStore

TOKEN_NAME = "telegram"
BAD_TOKEN = "The Telegram token in the Keychain is not in a bot token's form."
CONFIRM = "Pair with this account? Type y to confirm."
TOO_MANY_WRONG = "Too many wrong codes. Nothing was changed."
NO_CODE = "No code arrived. Nothing was changed."
NOT_PAIRED = "Nothing was changed."
PAIRED = "Paired."
SETTINGS_RESET = "It is written again with your other settings at their defaults."


@dataclass(frozen=True)
class PairParts:
    """What the command uses, so a test can give its own.

    `bot` makes the bot's side from the token. `new_code` gives six digits.
    `ask` shows a question and gives the line typed. `instance` is the
    one being paired, whose token and commands the lines you are shown
    name.
    """

    secrets: SecretStore
    bot: Callable[[Secret], PairingBot]
    new_code: Callable[[], str]
    ask: Callable[[str], str]
    out: TextIO
    errors: TextIO
    instance: Instance = "main"


def service_running(instance: Instance) -> str:
    """Give the refusal while the instance's service holds its store."""
    return f"Stop the service first: {command_of(instance)} service stop service."


SERVICE_RUNNING = service_running("main")


def add_token(keychain: str) -> str:
    """Give the line that puts the bot's token in the Keychain, under `keychain`.

    `-w` comes last, so the token is typed at its prompt.
    """
    return f"security add-generic-password -U -s {keychain} -a {TOKEN_NAME} -w"


def token_of(parts: PairParts) -> Secret | None:
    """Read the bot's token, or say why it cannot be used. Its value is never shown."""
    found = parts.secrets.get(TOKEN_NAME)
    if isinstance(found, Failure):
        print(f"{found.message}\n{_add_token(parts)}", file=parts.errors)
        return None
    if not has_token_form(found):
        print(f"{BAD_TOKEN}\n{_add_token(parts)}", file=parts.errors)
        return None
    return found


async def pair(folder: Path, zone: str, parts: PairParts) -> int:
    """Pair the bot with the account that sends the code, once you confirm it.

    Refused while the service holds the store. Nothing is saved until you
    type y.
    """
    held = lock_store(folder)
    if held is None:
        print(service_running(parts.instance), file=parts.errors)
        return 1
    try:
        checked = zone_of(zone)
        if isinstance(checked, Failure):
            print(checked.message, file=parts.errors)
            return 1
        token = token_of(parts)
        if token is None:
            return 1
        bot = parts.bot(token)
        try:
            return await _pair_with(bot, folder, zone, parts)
        finally:
            await bot.close()
    finally:
        os.close(held)


async def _pair_with(bot: PairingBot, folder: Path, zone: str, parts: PairParts) -> int:
    info = await bot.check()
    if isinstance(info, Failure):
        return _failed(info, parts)
    skipped = await bot.skip_waiting()
    if isinstance(skipped, Failure):
        return _failed(skipped, parts)
    code = parts.new_code()
    print(
        f"Send this code to @{info.user_name} from your Telegram account: {code}",
        file=parts.out,
    )
    found = await bot.wait_for_code(code)
    if isinstance(found, Failure):
        return _failed(found, parts)
    if isinstance(found, NoCode):
        print(TOO_MANY_WRONG if found.too_many_wrong else NO_CODE, file=parts.errors)
        return 1
    print(_account_line(found), file=parts.out)
    if parts.ask(CONFIRM).strip() != "y":
        print(NOT_PAIRED, file=parts.out)
        return 1
    saved = write_owner(folder, _paired(folder, found.user_id, zone, parts))
    if isinstance(saved, Failure):
        # Not "nothing was changed": the copy may have replaced the old file.
        print(saved.message, file=parts.errors)
        return 1
    finished = await bot.finish(found)
    if isinstance(finished, Failure):
        # The pairing is saved. Only the line in the chat is missing.
        print(
            f"Paired, but the line in the chat failed: {finished.message}",
            file=parts.out,
        )
        return 0
    print(PAIRED, file=parts.out)
    return 0


def _paired(folder: Path, user_id: int, zone: str, parts: PairParts) -> Owner:
    # Your other settings stay as they were. A file that cannot be read is
    # replaced, as pairing has always done, and you are told what it loses.
    before = read_owner(folder)
    if isinstance(before, Failure):
        print(f"{before.message} {SETTINGS_RESET}", file=parts.errors)
        before = Owner()
    return dataclasses.replace(before, telegram_user_id=user_id, zone=zone)


def _account_line(account: Account) -> str:
    name = "" if account.user_name is None else f" (@{account.user_name})"
    return f"The code came from {account.first_name}{name}."


def _failed(failure: Failure, parts: PairParts) -> int:
    print(f"{failure.message} {NOT_PAIRED}", file=parts.errors)
    return 1


def _add_token(parts: PairParts) -> str:
    return add_token(keychain_service(parts.instance))
