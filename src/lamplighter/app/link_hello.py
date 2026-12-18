"""How a command at the terminal greets the running service on the owner link."""

import importlib.metadata

from lamplighter.adapters import OwnerSocketClient
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import ClientInfo, LinkHelloParams


def terminal_hello() -> LinkHelloParams:
    """Give the hello of a command at the terminal."""
    version = importlib.metadata.version("lamplighter")
    return LinkHelloParams(
        protocols=(1,), client=ClientInfo(name="terminal", version=version)
    )


async def greeted(link: OwnerSocketClient) -> str | None | Refusal:
    """Say hello on `link`, and give None once the service has answered it.

    A connection that never opened, or ended before an answer, gives the
    refusal that says so, whose effect is unknown: no service is there to
    say anything. A service that refuses, as one still starting does,
    gives its words.
    """
    hello = await link.hello(terminal_hello())
    if not isinstance(hello, Refusal):
        return None
    return hello if hello.effect == "unknown" else hello.message.text
