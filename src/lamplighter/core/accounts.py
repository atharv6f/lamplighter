"""What an account of yours is, and how a tool of it is named to a model. Pure.

One app may have several accounts, each a server of its own with an id that
never changes, such as `gmail` and `gmail2`. A model is told of the app's tools
once, by the app's name, and the log holds each call under the account it was
made in: `gmail__search_threads` to the model, `gmail2__search_threads` in the log.
"""

from dataclasses import dataclass

from lamplighter.ports.owner_records import AccountColour, AccountSymbol, AccountUse

# A connector tool's model name is `<server>__<tool>`. No built-in tool,
# memory tool or job tool has two underscores in a row in its name.
SERVER_SEPARATOR = "__"


@dataclass(frozen=True, slots=True)
class Account:
    """One account: its id, the app it is of, and what you chose for it.

    `title` is what the app is called, `name` what you call the account, and
    `address` whose it is, as its service says. `company` says that an
    organization runs it. `symbol` and `colour` are the mark you picked for it.
    """

    id: str
    service: str
    title: str
    name: str
    address: str | None = None
    use: AccountUse = "fits"
    main: bool = True
    company: bool = False
    symbol: AccountSymbol | None = None
    colour: AccountColour | None = None

    @property
    def called(self) -> str:
        """What it is called where its app isn't shown beside it, as `Gmail: Work`."""
        return self.title if self.name == self.title else f"{self.title}: {self.name}"


def is_account_of(server: str, service: str) -> bool:
    """Say whether a server's id is one that an account of this app is given."""
    number = server.removeprefix(service)
    return server == service or (number != server and number.isdecimal())


def account_alone(server: str) -> Account:
    """Give the account of a server nothing is kept of, as the bench's made-up ones."""
    title = server.capitalize()
    return Account(server, server, title, title)


def full_name(account: str, tool: str) -> str:
    """Give the name of an account's tool in the log, from the tool's own name."""
    return f"{account}{SERVER_SEPARATOR}{tool}"


def server_of(name: str) -> str:
    """Give the server of a connector tool's name, the part before `__`."""
    return name.split(SERVER_SEPARATOR, 1)[0]


def tool_of(name: str) -> str:
    """Give the tool's own name in a connector tool's name, the part after `__`."""
    return name.split(SERVER_SEPARATOR, 1)[1]


def is_connector_name(name: str) -> bool:
    """Say whether a tool name is a connector tool's."""
    return SERVER_SEPARATOR in name
