"""The facts a person looks for first on a run or a model call, in words. Pure."""

from lamplighter.core import span_names as names
from lamplighter.core.usage_words import cache_hit_rate, exact_dollars
from lamplighter.ports import JsonObject, JsonValue


def run_at_a_glance(attributes: JsonObject) -> JsonObject:
    """Give a run's cost, its tokens, its use of the cache, and how it ended."""
    shown = _usage(
        cost=attributes.get(names.RUN_COST),
        sent=attributes.get(names.RUN_INPUT_TOKENS),
        read=attributes.get(names.RUN_CACHE_READ_TOKENS),
        written=attributes.get(names.RUN_CACHE_WRITE_TOKENS),
        output=attributes.get(names.RUN_OUTPUT_TOKENS),
    )
    unpriced = attributes.get(names.RUN_CALLS_WITHOUT_COST)
    if unpriced:
        shown["model calls with no price"] = unpriced
    shown["model calls"] = attributes[names.RUN_STEPS]
    shown["tool calls"] = attributes[names.RUN_TOOL_CALLS]
    _put(shown, "ended", attributes.get(names.RUN_END_REASON))
    _put(shown, "ended because", attributes.get(names.RUN_END_DETAIL))
    return shown


def model_at_a_glance(attributes: JsonObject) -> JsonObject:
    """Give a model call's cost, its tokens, its use of the cache, and its wait."""
    shown = _usage(
        cost=attributes.get(names.COST),
        sent=attributes.get(names.INPUT_TOKENS),
        read=attributes.get(names.CACHE_READ_TOKENS, 0),
        written=attributes.get(names.CACHE_WRITE_TOKENS, 0),
        output=attributes.get(names.OUTPUT_TOKENS),
    )
    _put(shown, "ms to first text", attributes.get(names.FIRST_TEXT_MS))
    return shown


def _usage(
    cost: JsonValue,
    sent: JsonValue,
    read: JsonValue,
    written: JsonValue,
    output: JsonValue,
) -> dict[str, JsonValue]:
    # `sent` counts every input token, those read from the cache included.
    shown: dict[str, JsonValue] = {
        "cost": exact_dollars(cost) if isinstance(cost, int) else "no price"
    }
    if isinstance(sent, int) and isinstance(read, int):
        shown["tokens sent"] = sent
        shown["read from the cache"] = read
        _put(shown, "written to the cache", written)
        shown["cache hit rate"] = cache_hit_rate(read, sent)
    _put(shown, "tokens written by the model", output)
    return shown


def _put(shown: dict[str, JsonValue], name: str, value: JsonValue) -> None:
    if value is not None:
        shown[name] = value
