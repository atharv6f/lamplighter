"""The daily report's line for each connector server that needs you now.

A server needs you when it is held back, was last seen with a tool changed
since you approved it, has no sign-in, or has one that ends within a week.
These are read from your folder, the store and the Keychain when the
report runs, so they say how things are now, whatever day the report is
of. Nothing is sent to any server.
"""

from datetime import datetime, timedelta

from lamplighter.adapters.broker import OAuthBroker, SavedSignIn, last_day
from lamplighter.app.connector_approval import held_back_line, read_connector
from lamplighter.app.connector_changed import changed_line
from lamplighter.app.connector_file import SERVER_NAME, FileLimits, server_names
from lamplighter.core import escaped
from lamplighter.ports import Failure

# A sign-in that ends within this long is said, so there is time to sign
# in again before a job needs it.
ENDS_SOON = timedelta(days=7)


async def states_needing_you(
    own_dir: str, store_dir: str, limits: FileLimits, broker: OAuthBroker, now: datetime
) -> list[str]:
    """Give one line for each server of your folder that needs you, in name order."""
    lines: list[str] = []
    for server in server_names(own_dir):
        # A file not named as a server is never read, and `connectors list`
        # says so.
        if SERVER_NAME.fullmatch(server) is None:
            continue
        record = read_connector(own_dir, store_dir, server, limits)
        if isinstance(record, str):
            lines.append(_held_back(server, record))
            continue
        changed = changed_line(store_dir, record)
        if changed is not None:
            lines.append(changed)
        elif record.sign_in.kind != "none":
            line = _sign_in_line(server, await broker.saved_sign_in(server), now)
            lines += [] if line is None else [line]
    return lines


def _held_back(server: str, why: str) -> str:
    # The review's line names the server already. A file that does not read
    # gives a line about the file.
    return why if why == held_back_line(server) else f"{server}: held back: {why}"


def _sign_in_line(
    server: str, saved: SavedSignIn | Failure, now: datetime
) -> str | None:
    again = f"lamplighter connectors sign-in {server}"
    if isinstance(saved, Failure) and saved.kind == "needs_user":
        return f"{server} needs a sign-in: {again}"
    if isinstance(saved, Failure):
        return f"{server}: sign-in not read: {escaped(saved.message)}"
    ends = saved.ends
    if ends is None or ends - now > ENDS_SOON:
        return None
    if ends <= now:
        return f"{server}: sign-in ended {last_day(ends)}: {again}"
    return f"{server}: sign-in ends {last_day(ends)}: {again}"
