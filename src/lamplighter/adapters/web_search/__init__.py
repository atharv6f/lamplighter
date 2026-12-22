"""Searches of the web through services that answer with no account."""

from lamplighter.adapters.web_search.keenable import KeenableSearch
from lamplighter.adapters.web_search.parallel import ParallelSearch

__all__ = ["KeenableSearch", "ParallelSearch"]
