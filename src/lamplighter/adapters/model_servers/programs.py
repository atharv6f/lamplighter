"""Tells whether the program on a port is a model server of yours, working here."""

import os
from collections.abc import Callable, Mapping

from lamplighter.adapters.model_servers.listener import Listener
from lamplighter.adapters.port_holder import HoldsPort
from lamplighter.ports import ServerKind

type FindListener = Callable[[int, float], Listener | None]
type FindLinked = Callable[[float], Mapping[str, bool] | None]


def is_kind(kind: ServerKind, program: str) -> bool:
    """Say whether the program at this full path is a server of this kind."""
    if kind == "lm_studio":
        # Its window and its server without a window run from these folders.
        return "/LM Studio.app/" in program or "/.lmstudio/" in program
    name = os.path.basename(program)
    return name == ("ollama" if kind == "ollama" else "llama-server")


def works_here(
    kind: ServerKind, model: str, find: FindListener, linked: FindLinked
) -> HoldsPort:
    """Give what says whether a port holds this kind of server, working on this Mac.

    llama.cpp can send its work to other computers, and LM Studio can offer
    their models as its own. Either then counts as another program. Ollama
    names such models in its own list, which its client reads.
    """

    def holds(port: int, seconds: float) -> bool | None:
        found = find(port, seconds / 2)
        if found is None:
            return None
        if not is_kind(kind, found.program):
            return False
        if kind == "llama_cpp":
            return not found.calls_out
        if kind == "lm_studio":
            away = linked(seconds / 2)
            return None if away is None else away.get(model) is False
        return True

    return holds
