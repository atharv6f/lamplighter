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
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, urlencode

from lamplighter.app.connector_file import FileLimits, MappingFile, read_mapping
from lamplighter.ports import OAuthSignIn, SignIn, StaticSignIn
from lamplighter.ports.owner_records import SetUpStep, SignInNeeds

FILES = Path(__file__).with_name("connector_files")


@dataclass(frozen=True, slots=True)
class Offer:
    """An account to connect: its server's name, what you call it, and its use."""

    server: str
    title: str
    about: str


# In the order the app shows them.
OFFERS = (
    Offer(
        "gmail",
        "Gmail",
        "Search and read your mail, and write drafts that you send yourself.",
    ),
    Offer(
        "calendar",
        "Google Calendar",
        "See your calendars, and add private events.",
    ),
    Offer("notion", "Notion", "Search and read your pages, and add private ones."),
    Offer(
        "slack",
        "Slack",
        "Search and read messages, save drafts, and send messages.",
    ),
    Offer(
        "github",
        "GitHub",
        "Read code, issues and pull requests, push to a branch, and review.",
    ),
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
        title="Make your own key at Google",
        say="Use the Google account you want to connect. On the page, create a"
        " project, give the key any name, tick the agreement and press Continue.",
        page=_GOOGLE_PERSONAL,
    ),
    SetUpStep(
        title="Copy its two values here",
        say="Google shows the secret only once. You do this one time: Gmail and"
        " Google Calendar use the same key.",
    ),
    SetUpStep(
        title="Sign in",
        say="Sign in with that same account, and tick every box Google shows.",
    ),
)
_GOOGLE_AGAIN = (
    SetUpStep(
        title="Sign in",
        say="Lamplighter uses the key you already made. Sign in with the same"
        " Google account, and tick every box Google shows.",
    ),
)
_NOTION = (
    SetUpStep(
        title="Sign in",
        say="Your browser opens. Pick the workspace Lamplighter may use, and allow"
        " it. Notion does not let a guest of a workspace connect.",
    ),
)
_SLACK_AGAIN = (
    SetUpStep(
        title="Sign in",
        say="Lamplighter uses the app you already made. Slack shows what it may"
        " see, and you allow it.",
    ),
)
_SIGN_IN = SetUpStep(
    title="Sign in", say="Your browser opens at the service, and you allow it there."
)
_AS_YOUR_FILE_SAYS = SetUpStep(
    title="Give what your file asks for",
    say="You changed this account's file, so Lamplighter has no page to open for it.",
)
# The sign-in of each account that needs nothing first. A Slack app and a
# Google key are kept with the first sign-in that used them.
_ONE_PRESS = {
    "gmail": _GOOGLE_AGAIN,
    "calendar": _GOOGLE_AGAIN,
    "notion": _NOTION,
    "slack": _SLACK_AGAIN,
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
            title="Make a token at GitHub",
            say="The page opens filled in, for 90 days. Pick the repositories"
            " Lamplighter may use, then press Generate token.",
            page=page + urlencode(_GITHUB_TOKEN, quote_via=quote),
        ),
        SetUpStep(
            title="Copy it here",
            say="GitHub shows it only once. Give the day it ends too.",
        ),
        SetUpStep(
            title="Connect",
            say="Lamplighter tries the token at once, and tells you if GitHub"
            " refuses it.",
        ),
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
            title="Make a Slack app of your own",
            say="Slack lets only an app of your own workspace read its messages."
            " The page opens filled in: pick the workspace, then press Next and"
            " Create.",
            page="https://api.slack.com/apps?" + urlencode(asked, quote_via=quote),
        ),
        SetUpStep(
            title="Copy its Client ID here",
            say="It is on the app's Basic Information page, under App Credentials.",
        ),
        SetUpStep(
            title="Sign in",
            say="Slack shows what Lamplighter may see, and you allow it. Some"
            " workspaces ask an admin first.",
        ),
    )
