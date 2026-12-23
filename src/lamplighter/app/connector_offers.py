"""The accounts Lamplighter knows how to connect to, and what each asks of you first.

Each has a mapping file in `connector_files/`, shipped with this code, so
connecting one needs no file of yours. What you do before a sign-in
depends on what its service lets an app do on its own:
- Notion registers an app by itself, so there is only the sign-in.
- Google and Slack know only apps made on their own pages. The one made for
  Gmail is good for Calendar too.
- GitHub is given a token, made on its own page.

A page that can be opened filled in is given that way, from what the
mapping file asks for, so the two cannot differ.
"""

import json
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, urlencode

from lamplighter.app.connector_file import FileLimits, MappingFile, read_mapping
from lamplighter.core import GrantedSet, brief_spec, granted_sets, with_briefs
from lamplighter.ports import (
    ConnectorServer,
    OAuthSignIn,
    SignIn,
    StaticSignIn,
    ToolSpec,
)
from lamplighter.ports.owner_records import SetUpStep, SignInNeeds

FILES = Path(__file__).with_name("connector_files")


@dataclass(frozen=True, slots=True)
class Offer:
    """An account to connect: its server's name, and what you call it."""

    server: str
    title: str


# In the order the app shows them.
OFFERS = (
    Offer("gmail", "Gmail"),
    Offer("calendar", "Google Calendar"),
    Offer("notion", "Notion"),
    Offer("slack", "Slack"),
    Offer("github", "GitHub"),
)

# Google's page for a client that only your own account can use. It turns on
# the Gmail and Calendar services too, needs no review by Google, and its
# sign-ins have no end. Google's own guide gives the link's parts.
_GOOGLE_PERSONAL = (
    "https://console.cloud.google.com/auth/overview/personal?"
    + urlencode({"apis": "ws,wsmcp", "clientType": "desktop", "isAgent": "true"})
)
_GOOGLE_CLIENT = (
    SetUpStep(
        title="Create a key at Google",
        say="Use the Google account you want to connect. Create a project, name the"
        " key, tick the agreement and click Continue.",
        page=_GOOGLE_PERSONAL,
    ),
    SetUpStep(
        title="Paste the key here",
        say="Google shows the secret only once.",
    ),
    SetUpStep(
        title="Sign in",
        say="Tick every box Google shows.",
    ),
)
_GOOGLE_AGAIN = (
    SetUpStep(
        title="Sign in",
        say="Use the Google account you created the key with, and tick every box.",
    ),
)
_NOTION = (
    SetUpStep(
        title="Sign in",
        say="You can't connect a workspace where you're a guest.",
    ),
)
_SIGN_IN = SetUpStep(title="Sign in")
_AS_YOUR_FILE_SAYS = SetUpStep(
    title="Paste what your file asks for",
    say="You've edited this account's file, so there's no page to open for it.",
)
# The sign-in of each account that needs nothing typed and still has
# something to say. A Google key is kept with the first sign-in that used it.
_ONE_PRESS = {
    "gmail": _GOOGLE_AGAIN,
    "calendar": _GOOGLE_AGAIN,
    "notion": _NOTION,
}
# What the rows of GitHub's file need, in the words of GitHub's page.
_GITHUB_TOKEN = {
    "name": "Lamplighter",
    "description": "Lets Lamplighter read and change the repositories you pick.",
    "expires_in": "90",
    "contents": "write",
    "pull_requests": "write",
    "issues": "read",
    "metadata": "read",
}


def offer_named(server: str) -> Offer | None:
    """Give the offer of the server of this name, or None when it is not offered."""
    return next((offer for offer in OFFERS if offer.server == server), None)


def offered_bytes(offer: Offer) -> bytes:
    """Give the bytes of the mapping file shipped for an offer."""
    return (FILES / f"{offer.server}.toml").read_bytes()


def offered_file(offer: Offer, limits: FileLimits) -> MappingFile:
    """Give the mapping file shipped for an offer, read as one of yours is."""
    read = read_mapping(offer.server, offered_bytes(offer), limits)
    assert isinstance(read, MappingFile), "a shipped file reads"
    return read


def sets_of(servers: Sequence[ConnectorServer]) -> tuple[GrantedSet, ...]:
    """Give the sets a chat is granted, with a short form of each account's reads.

    A read others can see, such as one that marks a message as read, has
    none, and nor has a change: the model reads its whole text first.
    """
    briefs = {brief.name: brief for server in servers for brief in _briefs_of(server)}
    return with_briefs(granted_sets(servers), briefs)


def _briefs_of(server: ConnectorServer) -> Iterator[ToolSpec]:
    offer = offer_named(server.name)
    # A server you added yourself has only the name of its file.
    title = server.name.capitalize() if offer is None else offer.title
    abouts = {each.full_name: each.about for each in server.sets}
    for row in server.rows:
        if row.action_class == "read" and not row.seen_by_others:
            whole = ToolSpec(row.model_name, row.description, row.arguments_schema)
            brief = brief_spec(whole, title, abouts[row.set_name])
            if brief is not None:
                yield brief


def sign_in_needs(sign_in: SignIn, client_known: bool) -> SignInNeeds:
    """Give what you must give to sign in, when a client for it is known or not."""
    match sign_in:
        case StaticSignIn():
            return "token"
        case OAuthSignIn(client="typed", client_secret=secret) if not client_known:
            return "client_id_and_secret" if secret else "client_id"
        case _:
            return "nothing"


def set_up_steps(
    server: str, sign_in: SignIn, needs: SignInNeeds
) -> tuple[SetUpStep, ...]:
    """Give what you do to connect an offered server, in order, the sign-in last.

    When something is needed of you, the step before the last is where you
    give it.
    """
    match server, needs:
        case _, "nothing":
            return _ONE_PRESS.get(server, (_SIGN_IN,))
        case "github", "token":
            return _github_token()
        case "slack", "client_id":
            assert isinstance(sign_in, OAuthSignIn), "only OAuth has a client"
            return _slack_app(sign_in)
        case "gmail" | "calendar", "client_id_and_secret":
            return _GOOGLE_CLIENT
        case _:
            # Your own file asks for something else than the shipped one, so
            # the page the service has for that one would not fit.
            return (_AS_YOUR_FILE_SAYS, _SIGN_IN)


def _github_token() -> tuple[SetUpStep, ...]:
    page = "https://github.com/settings/personal-access-tokens/new?"
    return (
        SetUpStep(
            title="Create a token at GitHub",
            say="The form is filled in. Pick your repositories, then click Generate"
            " token.",
            page=page + urlencode(_GITHUB_TOKEN, quote_via=quote),
        ),
        SetUpStep(
            title="Paste the token here",
            say="GitHub shows it only once.",
        ),
        SetUpStep(title="Connect"),
    )


def _slack_app(sign_in: OAuthSignIn) -> tuple[SetUpStep, ...]:
    # Slack makes an app from a manifest in the link, so the scopes, the
    # address it answers at and the MCP switch are not yours to set.
    redirect = f"http://{sign_in.redirect_host}:{sign_in.redirect_port}/callback"
    manifest = {
        "display_information": {"name": "Lamplighter"},
        "oauth_config": {
            "redirect_urls": [redirect],
            "scopes": {"user": list(sign_in.scopes)},
            "pkce_enabled": True,
        },
        "settings": {"is_mcp_enabled": True},
    }
    asked = {"new_app": "1", "manifest_json": json.dumps(manifest)}
    return (
        SetUpStep(
            title="Create a Slack app",
            say="The form is filled in. Pick your workspace, then click Next and"
            " Create.",
            page="https://api.slack.com/apps?" + urlencode(asked, quote_via=quote),
        ),
        SetUpStep(
            title="Paste its Client ID here",
            say="It's under Basic Information, in App Credentials.",
        ),
        SetUpStep(
            title="Sign in",
            say="Some workspaces need an admin to approve your app first.",
        ),
    )
