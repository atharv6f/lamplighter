"""The value of a secret is read in a few places only, and held in one."""

import re
from pathlib import Path

SOURCE = Path(__file__).parents[1] / "src" / "lamplighter"
# The model adapters and the checks of a key set the header, the
# Telegram adapter builds the URL of each call, the heartbeat ping
# checks and calls its URL, the scan builds its forms, the MCP client
# over HTTP sets the bearer header, a local connector server is given
# its token in a variable, the Keychain adapter writes a value to
# `security` and compares what it reads back, the broker's item is
# encoded with each secret's fingerprint, a refresh sends its refresh
# token and client secret in the request's body, and the browser reads a
# site's sign-in from its pieces, and the git remote writes its token
# into the pipe its credential helper reads. The link compares a key it
# just checked with the one in the Keychain by then, and the made-up
# check of the tests looks a key up in the ones it takes.
REVEALS = {
    "adapters/anthropic/client.py",
    "adapters/anthropic/key_check.py",
    "adapters/browser/sign_ins.py",
    "adapters/broker/item.py",
    "adapters/broker/token_requests.py",
    "adapters/fake_key_check.py",
    "adapters/git_remote/remote.py",
    "adapters/heartbeat_ping.py",
    "adapters/keychain.py",
    "adapters/mcp/launch.py",
    "adapters/mcp_http.py",
    "adapters/redacting/forms.py",
    "adapters/responses/client.py",
    "adapters/responses/key_check.py",
    "adapters/telegram/api.py",
    "app/link/secrets.py",
}


def files_with(pattern: str) -> set[str]:
    return {
        str(path.relative_to(SOURCE))
        for path in SOURCE.rglob("*.py")
        if re.search(pattern, path.read_text())
    }


def test_reveal_is_called_only_where_the_value_must_be_used() -> None:
    assert files_with(r"\.reveal\(") <= REVEALS


def test_the_value_is_held_only_by_the_secret() -> None:
    assert files_with(r"\._value\b") <= {"ports/secret_store.py"}
