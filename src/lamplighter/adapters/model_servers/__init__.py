"""Finds Ollama, LM Studio and llama.cpp where they already run on this Mac."""

from lamplighter.adapters.model_servers.finder import INSTALLED, LocalServers
from lamplighter.adapters.model_servers.link_check import linked_models
from lamplighter.adapters.model_servers.listener import Listener, listener_on
from lamplighter.adapters.model_servers.programs import works_here

__all__ = [
    "INSTALLED",
    "Listener",
    "LocalServers",
    "linked_models",
    "listener_on",
    "works_here",
]
