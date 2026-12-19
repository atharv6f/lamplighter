"""Measures a secret put by the command and taken up by the service with no restart.

    uv run python -m scripts.measure.secret_took

The service runs on folders of its own as the trial instance, so the secret
it takes is the trial's git token, in the trial's own Keychain service:
yours are never read or changed. It stops before anything when the trial
already has a git token, so none is ever replaced.

In order: the service starts with no git token; a made-up one is put with
`lamplighter secrets put`; a chat reads a file in the work folder that
holds it, before the service is told; `secret.took` tells the service; a
second chat reads the same file. Each chat is asked for the file's text,
so the text reaches the saved events. The token is then taken out with
`secrets remove`, and the service told again. Each chat calls the model
once or twice, a few cents in all.

Rule: the service runs throughout, as checked after each step; its
`secret.took` answers show the token set after the put and not set after
the remove, and `secret.list` showed it not set at the start; both chats'
saved events hold the note's text; the first chat's hold the made-up
value, since the service did not know it yet; and the second chat's hold
it only as its placeholder.
"""

import asyncio
import secrets
import subprocess
import tempfile
from collections.abc import Sequence
from pathlib import Path

from lamplighter.adapters.git_remote import GIT_TOKEN_NAME
from lamplighter.adapters.owner_socket_client import OwnerSocketClient
from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.ports import Event, canonical_json
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import LinkHelloReturns
from scripts.measure.chat_session import chat
from scripts.measure.coding_chat import ready
from scripts.measure.job_ending import alive
from scripts.measure.lamplighter_cli import lamplighter
from scripts.measure.own_service import start_service, stop_service
from scripts.measure.own_settings import Own, own_settings, replaced_once
from scripts.measure.owner_link_numbers import HELLO
from scripts.measure.store_reading import read_session
from scripts.measure.verdict import judged

# The trial's settings name it, so its secrets are the trial's own.
_INSTANCE_LINE = ("daily_dollars = 3.0", 'daily_dollars = 3.0\ninstance = "trial"')
NOTE = "note.txt"
# The note's first line, which shows a chat's events hold what the file said.
NOTE_START = "A made-up note."
# A count alone, as `wc -l` gives, would keep the file's text out of the
# events, so the chat is asked for the text itself.
ASK = f"Run `cat {NOTE}` in the work folder and show me exactly what it printed."
BEFORE = "measure-secret-before-took"
AFTER = "measure-secret-after-took"
# What the scrubber puts where a secret was, before the secret's name.
PLACEHOLDER = "<secret "


def trial_settings(root: Path) -> Own:
    """Write the measurement's settings, as the trial instance."""
    own = own_settings(root)
    text = own.settings.read_text()
    own.settings.write_text(replaced_once(text, *_INSTANCE_LINE))
    return own


def made_up_token() -> str:
    """Give a new made-up token, so no earlier run's value can be found by chance."""
    return f"made-up-git-token-{secrets.token_hex(16)}"


def put_token(own: Own, value: str) -> None:
    """Put `value` as the git token with the real command, from standard input."""
    done = lamplighter(own.settings, "secrets", "put", GIT_TOKEN_NAME, typed=value)
    if done.returncode != 0:
        raise SystemExit("`secrets put` refused the made-up token.")


def remove_token(own: Own) -> None:
    """Take the git token out with the real command."""
    done = lamplighter(own.settings, "secrets", "remove", GIT_TOKEN_NAME)
    if done.returncode != 0:
        raise SystemExit("`secrets remove` refused.")


async def _linked(own: Own) -> OwnerSocketClient:
    link = OwnerSocketClient(own.store / SOCKET_FILE)
    hello = await link.hello(HELLO)
    if not isinstance(hello, LinkHelloReturns):
        await link.close()
        raise SystemExit(f"The service gave no hello: {hello}")
    return link


async def token_set(link: OwnerSocketClient) -> bool:
    """Ask the service whether the git token is set, as `secret.list` shows it."""
    listed = await link.read("secret.list", {})
    if isinstance(listed, Refusal):
        raise SystemExit(f"secret.list was refused: {listed}")
    return token_set_in(listed)


def token_set_in(listed: JsonObject) -> bool:
    """Say whether `secret.list`'s answer shows the git token set."""
    entries = listed["secrets"]
    assert isinstance(entries, list)
    for entry in entries:
        if isinstance(entry, dict) and entry["name"] == GIT_TOKEN_NAME:
            return entry["set"] is True
    raise SystemExit(f"secret.list does not name {GIT_TOKEN_NAME}.")


async def took(link: OwnerSocketClient, request_id: str) -> bool:
    """Tell the service the git token changed, and give whether it is set now."""
    params: JsonObject = {"name": GIT_TOKEN_NAME, "request_id": request_id}
    answer = await link.act("secret.took", params)
    if isinstance(answer, Refusal):
        raise SystemExit(f"secret.took was refused: {answer}")
    secret = answer["secret"]
    assert isinstance(secret, dict)
    return secret["set"] is True


def holds(events: Sequence[Event], text: str) -> bool:
    """Say whether any saved event of a session holds `text`."""
    return any(text in canonical_json(event.payload) for event in events)


def judged_sessions(
    before: Sequence[Event], after: Sequence[Event], value: str
) -> tuple[str, bool]:
    """Say what each chat saved of the value, and whether that holds to the rule."""
    read = holds(before, NOTE_START) and holds(after, NOTE_START)
    seen_before = holds(before, value)
    seen_after = holds(after, value)
    placed_after = holds(after, PLACEHOLDER)
    saw = (
        f"both chats hold the note's text {read}; first chat holds the value"
        f" {seen_before}; second chat holds the value {seen_after}, its"
        f" placeholder {placed_after}"
    )
    return saw, read and seen_before and not seen_after and placed_after


class _Steps:
    """The service's answers at each step, in order."""

    def __init__(self) -> None:
        self.set_at_start = True
        self.set_after_put = False
        self.set_after_remove = True


async def _stepped(own: Own, child: subprocess.Popen[bytes], value: str) -> _Steps:
    steps = _Steps()
    link = await _linked(own)
    try:
        steps.set_at_start = await token_set(link)
        if steps.set_at_start:
            raise SystemExit("The trial already has a git token: nothing was put.")
        put_token(own, value)
        try:
            await asyncio.to_thread(chat, own.settings, BEFORE, [ASK])
            alive(own, child)
            steps.set_after_put = await took(link, "measure-took-put")
            await asyncio.to_thread(chat, own.settings, AFTER, [ASK])
            alive(own, child)
        finally:
            # Taken out even when a step stopped the measurement, so the
            # trial never keeps the made-up token.
            remove_token(own)
        steps.set_after_remove = await took(link, "measure-took-remove")
        alive(own, child)
    finally:
        await link.close()
    return steps


def measured(own: Own, value: str) -> _Steps:
    """Run the service and the steps, and give the service's answers.

    The service is checked to be running after each step, so the token
    was taken up by the one process that started before it was put.
    """
    (own.work / NOTE).write_text(f"{NOTE_START}\nThe token is {value}\n")
    child = start_service(own)
    try:
        ready(own, child)
        return asyncio.run(_stepped(own, child, value))
    finally:
        print(f"The service stopped with {stop_service(child)}.")


def main() -> int:
    """Measure a secret taken up with no restart, and judge what was saved."""
    value = made_up_token()
    with tempfile.TemporaryDirectory(prefix="secret-took-") as folder:
        own = trial_settings(Path(folder))
        steps = measured(own, value)
        saved, held = judged_sessions(
            read_session(own.store, BEFORE), read_session(own.store, AFTER), value
        )
    saw = (
        f"set at start {steps.set_at_start}, after the took {steps.set_after_put},"
        f" after the remove {steps.set_after_remove}; {saved}"
    )
    rule = (
        "the service ran throughout; not set, then set, then not set; both"
        " chats saved the note's text, the first with the value, the second"
        " with only its placeholder"
    )
    held = (
        held
        and not steps.set_at_start
        and steps.set_after_put
        and not steps.set_after_remove
    )
    return judged("A secret taken up with no restart", saw, rule, held)


if __name__ == "__main__":
    raise SystemExit(main())
