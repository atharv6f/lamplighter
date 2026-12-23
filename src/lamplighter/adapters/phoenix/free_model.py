"""Tells Phoenix of a model on this Mac, so that its charts name it. Pure.

Phoenix's charts of the most used models draw only models on its own price
list. A model that runs on this Mac is on no such list, so its calls and
tokens count in every other chart and are missing from those.
"""

import re
from collections.abc import Sequence
from typing import cast

from lamplighter.adapters.phoenix.graphql import answered, field
from lamplighter.ports import MODEL_LABEL_ATTRIBUTE, JsonObject, Span

_LIST = """query {
  generativeModels(first: 1000) { edges { node { name kind } } }
}"""
_CREATE = """mutation ($input: CreateModelMutationInput!) {
  createModel(input: $input) { model { name } }
}"""


def free_model_names(spans: Sequence[Span]) -> list[str]:
    """Give the name of each model on this Mac that a span is a call of, once."""
    said = [span.attributes.get(MODEL_LABEL_ATTRIBUTE) for span in spans]
    return list(dict.fromkeys(name for name in said if isinstance(name, str)))


def which_are_listed() -> JsonObject:
    """Give the body of the question for the models on Phoenix's price list."""
    return {"query": _LIST}


def add_free(name: str) -> JsonObject:
    """Give the body that adds a model with a price of 0 to Phoenix's list."""
    # The two kinds of token Phoenix needs a price for. It takes the price of
    # the first for tokens read from the cache too.
    kinds = {"input": "PROMPT", "output": "COMPLETION"}
    prices = [
        {"tokenType": token, "kind": kind, "costPerMillionTokens": 0}
        for token, kind in kinds.items()
    ]
    return {
        "query": _CREATE,
        "variables": {
            "input": {
                "name": name,
                "namePattern": f"^{re.escape(name)}$",
                "costs": list(prices),
            }
        },
    }


def names_listed(body: bytes) -> set[str] | None:
    """Give the names on the list that are not Phoenix's own, or None if unreadable."""
    edges = field(field(answered(body), "generativeModels"), "edges")
    if not isinstance(edges, list):
        return None
    nodes = [field(edge, "node") for edge in cast(list[object], edges)]
    names = [field(node, "name") for node in nodes if field(node, "kind") == "CUSTOM"]
    return {name for name in names if isinstance(name, str)}


def was_added(body: bytes) -> bool:
    """Say whether Phoenix answers that it took the model onto its list."""
    return field(answered(body), "createModel") is not None
