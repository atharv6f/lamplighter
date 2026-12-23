"""What the Keychain keeps of a ChatGPT sign-in: its tokens, and the app's own id.

The tokens are one item, so a new pair takes the old one's place at once: a
refresh token is good for one use. The registration is an item of its own,
since it stays when you sign out. OpenAI gives each Mac its own client id at
the first sign-in, and signing in again without it would register another.

Each item is plain words with `|` between them. The Keychain's program takes
a value as one word with no quotes, so it is not JSON.
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from lamplighter.ports import Secret

SIGN_IN_ITEM = "chatgpt"
APP_ITEM = "chatgpt_app"
_NEXT = "|"
# The whole line of the Keychain's program holds 4,095 bytes, and its fixed
# part takes the rest.
_MOST_CHARACTERS = 4_000
_SECONDS = re.compile(r"[0-9]{1,11}")
_NEVER = datetime(1970, 1, 1, tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class PlanSignIn:
    """The tokens of a sign-in. `runs_out` is when the access token does.

    `access` is None where only the refresh token is known.
    """

    refresh: Secret
    access: Secret | None
    runs_out: datetime


@dataclass(frozen=True, slots=True)
class App:
    """This app as OpenAI knows it on this Mac.

    `host` names the Mac by a random word, chosen before the first sign-in.
    `client` is the id OpenAI gave it then, or None before that.
    """

    host: str
    client: str | None


def as_item(sign_in: PlanSignIn) -> Secret:
    """Give the sign-in as the value the Keychain keeps.

    An access token too long to fit is left out. It lasts an hour, and the
    refresh token gives the next one.
    """
    access = "" if sign_in.access is None else sign_in.access.reveal()
    refresh = sign_in.refresh.reveal()
    seconds = str(int(sign_in.runs_out.timestamp()))
    text = _NEXT.join((seconds, access, refresh))
    if len(text) > _MOST_CHARACTERS:
        text = _NEXT.join(("0", "", refresh))
    return Secret(SIGN_IN_ITEM, text)


def from_item(item: Secret) -> PlanSignIn | None:
    """Give the sign-in a saved value holds, or None for one that is not whole."""
    words = item.reveal().split(_NEXT, 2)
    if len(words) != 3 or not _SECONDS.fullmatch(words[0]) or not words[2]:
        return None
    return PlanSignIn(
        refresh=Secret("chatgpt_refresh", words[2]),
        access=Secret("chatgpt_access", words[1]) if words[1] else None,
        runs_out=_NEVER + timedelta(seconds=int(words[0])),
    )


def tokens_in(item: Secret) -> tuple[Secret, ...]:
    """Give each token a saved value holds, so a scan can look for them."""
    sign_in = from_item(item)
    if sign_in is None:
        return ()
    both = (sign_in.refresh, sign_in.access)
    return tuple(token for token in both if token is not None)


def app_as_item(app: App) -> Secret:
    """Give the registration as the value the Keychain keeps."""
    return Secret(APP_ITEM, _NEXT.join((app.host, app.client or "")))


def app_from_item(item: Secret) -> App:
    """Give the registration a saved value holds."""
    host, _, client = item.reveal().partition(_NEXT)
    return App(host, client or None)
