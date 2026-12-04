"""The credential helper git runs: the sign-in for `https` to `github.com` alone.

Git runs it as `<python> -I credential_helper.py <n> <action>`, with its
request on standard input. The token is read from descriptor `<n>`, the
reading end of a pipe the harness filled, so it is never in an argument,
the environment or a file. This file imports nothing of the harness, as
`-I` leaves the package off the path.
"""

import os
import sys

# Only GitHub's own host gets the token, and only over `https`.
_PROTOCOL = "https"
_HOST = "github.com"


def answer(action: str, request: str, token_fd: int) -> str:
    """Give what to print for git's `action` and `request`: the sign-in, or nothing.

    Only `get` is answered. Git also says `store` after a sign-in worked
    and `erase` after one was refused; the helper keeps nothing, so it has
    nothing to do for either.
    """
    if action != "get":
        return ""
    fields = dict(line.split("=", 1) for line in request.splitlines() if "=" in line)
    if fields.get("protocol") != _PROTOCOL or fields.get("host") != _HOST:
        return ""
    token = _read_all(token_fd)
    # A token on two lines would add a field of its own to the answer.
    if not token or not token.isprintable():
        return ""
    return f"username=x-access-token\npassword={token}\n"


def _read_all(descriptor: int) -> str:
    chunks: list[bytes] = []
    while chunk := os.read(descriptor, 4096):
        chunks.append(chunk)
    return b"".join(chunks).decode("utf-8", "replace")


if __name__ == "__main__":
    sys.stdout.write(answer(sys.argv[2], sys.stdin.read(), int(sys.argv[1])))
