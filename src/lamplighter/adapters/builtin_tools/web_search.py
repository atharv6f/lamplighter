"""The web_search tool: the best pages for a query, each with the part that fits it."""

from lamplighter.ports import (
    Clock,
    Failure,
    JsonObject,
    ToolResult,
    ToolSpec,
    WebHit,
    WebHits,
    WebSearch,
    utc_text,
)

MOST_QUERY_CHARS = 400
MOST_HITS = 10
_USUAL_HITS = 5
# About 500 tokens a hit: enough for the passage that answers, while five
# hits stay small beside a local model's window.
MOST_HIT_CHARS = 2_000
_INDENT = "   "

SPEC = ToolSpec(
    name="web_search",
    description=(
        "Search the web. Gives the best pages, each with its title, address, date when"
        " known, and the passage that fits. The passages often answer by themselves."
        " Read a page whole with web_fetch when they do not. End your answer with the"
        " full address of each page it came from."
    ),
    arguments_schema={
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "minLength": 1,
                "maxLength": MOST_QUERY_CHARS,
                "description": (
                    "A full question, or the page you want described. For recent"
                    " things use the year of today's date, and no year when you do"
                    " not know it. Leave out names, addresses and other private"
                    " details the search does not need: the service may keep them."
                ),
            },
            "count": {
                "type": "integer",
                "minimum": 1,
                "maximum": MOST_HITS,
                "description": f"How many pages. {_USUAL_HITS} when left out.",
            },
        },
        "required": ["query"],
        "additionalProperties": False,
    },
)


class NoSearch:
    """Refuses every search and reaches nothing, for a session with no network."""

    async def search(self, query: str, most: int) -> WebHits | Failure:
        """Say that there is no search here."""
        return Failure(
            kind="unavailable",
            effect="none",
            message="There is no web search here.",
            source="WebSearch/none",
        )


async def web_search(
    search: WebSearch, clock: Clock, arguments: JsonObject
) -> ToolResult:
    """Search once, and give the hits as text the model can cite from."""
    query, count = arguments.get("query"), arguments.get("count", _USUAL_HITS)
    if not isinstance(query, str) or not 0 < len(query) <= MOST_QUERY_CHARS:
        return _error(f"web_search needs a query of 1 to {MOST_QUERY_CHARS} letters.")
    if type(count) is not int or not 1 <= count <= MOST_HITS:
        return _error(f"count is a whole number from 1 to {MOST_HITS}.")
    # One line, since a query may hold a page's text and starts a line below.
    query = " ".join(query.split())
    if not query:
        return _error("web_search needs a query that is not blank.")
    found = await search.search(query, count)
    if isinstance(found, Failure):
        return _error(f"The search did not work. {found.message}")
    return ToolResult(_shown(query, found, utc_text(clock.now())[:10]), False, "none")


def _shown(query: str, found: WebHits, day: str) -> str:
    # Only this file writes a line that is not indented, so no page can fake
    # a result, or an address, that the search did not give.
    head = f"Results for: {query}\nSearched with {found.service} on {day} (UTC)."
    hits = [_hit(number, hit) for number, hit in enumerate(found.hits, start=1)]
    return "\n\n".join([head, *(hits or ["No results."])])


def _hit(number: int, hit: WebHit) -> str:
    lines = [f"{number}. {hit.title}", f"{_INDENT}URL: {hit.url}"]
    if hit.published is not None:
        lines.append(f"{_INDENT}Published: {hit.published}")
    text = hit.text.strip()
    if len(text) > MOST_HIT_CHARS:
        text = f"{text[:MOST_HIT_CHARS].rstrip()} ..."
    # splitlines knows every character that a reader may take for a new line.
    lines.extend(f"{_INDENT}{line}".rstrip() for line in text.splitlines())
    return "\n".join(lines)


def _error(text: str) -> ToolResult:
    return ToolResult(text, True, "none")
