"""A connection that has already said hello, for laws that test what follows."""

from lamplighter.ports.owner_link import OwnerLink
from lamplighter.ports.owner_records import (
    ClientInfo,
    LinkHelloParams,
    LinkHelloReturns,
)
from tests.owner_link.links import LinkUnderTest

HELLO = LinkHelloParams(protocols=(1,), client=ClientInfo(name="test", version="0.0.1"))


async def greeted(link: LinkUnderTest) -> tuple[OwnerLink, LinkHelloReturns]:
    """Give a new connection after `link.hello`, and the service's answer."""
    connection = link.connect()
    hello = await connection.hello(HELLO)
    assert isinstance(hello, LinkHelloReturns), hello
    return connection, hello
