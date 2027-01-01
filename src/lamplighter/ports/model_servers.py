"""The port for finding the model servers that already run on this Mac."""

from dataclasses import dataclass
from typing import Literal, Protocol

from lamplighter.ports.effort import EffortRange

# `lamplighter` stands for the model files already on this Mac, each of which
# this product runs itself. No server of that kind is ever looked for.
type ServerKind = Literal["ollama", "lm_studio", "llama_cpp", "lamplighter"]
# `loading` is up and not ready yet. `needs_token` asks for a token of its
# own. `closed` is an app that is installed and serves nothing now.
# `unreadable` answered in a way this repo does not know.
type ServerState = Literal["ready", "loading", "needs_token", "closed", "unreadable"]


@dataclass(frozen=True)
class FoundModel:
    """One model a server offers for chat.

    `name` is what a request calls it, and `label` is the name to show.
    `size_bytes` is its size on the disk. `window` is the most tokens, prompt
    and reply together, it can be run with here. `tools` says whether it can
    call tools. `images` says whether it sees images. Each of the four is
    None when the server does not say.
    `on_this_mac` is True only when it was shown that the model runs here,
    and False when it runs elsewhere or nothing shows where.
    `table_bytes` is the part of its size that stays on the disk while it
    runs, and takes no memory. It is 0 when the server does not say.
    `thinking` is how hard it can be told to think, as far as the server says.
    """

    name: str
    label: str
    size_bytes: int | None
    window: int | None
    tools: bool | None
    on_this_mac: bool
    images: bool | None = None
    table_bytes: int = 0
    thinking: EffortRange = EffortRange()


@dataclass(frozen=True)
class FoundServer:
    """One model server on this Mac, and the models it offers.

    `models` is empty in every state but `ready`.
    """

    kind: ServerKind
    address: str
    state: ServerState
    models: tuple[FoundModel, ...]


class ModelServers(Protocol):
    """The model servers on this Mac that you installed yourself.

    Callers can rely on this:

    - `look` changes nothing. It loads no model, starts no app, and sends
      nothing off this Mac.
    - A server is given only when the program that holds its port is the one
      its kind names. A tunnel or a proxy on that port is not given.
    - The server this product runs for itself is not given.
    - No server found is an empty answer. Nothing expected is raised.
    - Models that only make embeddings are left out.
    - The answer comes within ten seconds.
    """

    async def look(self) -> tuple[FoundServer, ...]:
        """Give each server there now, in the same order each time."""
        ...
