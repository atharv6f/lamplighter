"""The saved things your messages link, and how the model is shown them."""

import json

from lamplighter.core.harness_texts import (
    linked_artifact,
    linked_chat,
    linked_fact,
    linked_job,
    newer_turns,
)
from lamplighter.ports import (
    JsonObject,
    NewerTurns,
    SentLink,
    TextPart,
    from_stored,
    to_plain,
)


def links_of(payload: JsonObject) -> tuple[SentLink, ...]:
    """Give the things a message links, in their own order.

    One saved before it could link any has none. Raises ValueError for
    links that do not fit.
    """
    saved = payload.get("links", [])
    if not isinstance(saved, list):
        raise ValueError("the links of a message are a list")
    return tuple(from_stored(SentLink, link) for link in saved)


def newer_of(payload: JsonObject) -> tuple[NewerTurns, ...]:
    """Give the chats that went on since an earlier message linked them.

    Raises ValueError for saved ones that do not fit.
    """
    saved = payload.get("newer", [])
    if not isinstance(saved, list):
        raise ValueError("the newer turns of linked chats are a list")
    return tuple(from_stored(NewerTurns, each) for each in saved)


def shown_links(payload: JsonObject) -> tuple[TextPart, ...]:
    """Give a message's links as the model is shown them, then what is newer.

    A chat is wrapped as outside text is, whether it holds any or not: what
    was asked for in it is not asked for here. The key order is fixed, so
    the note comes before the text it is about.
    """
    links = (TextPart(_shown(link)) for link in links_of(payload))
    newer = (
        TextPart(newer_turns(each.chat, each.count, each.first))
        for each in newer_of(payload)
    )
    return (*links, *newer)


def with_links_left_out(payload: JsonObject) -> JsonObject:
    """Give a message's payload with no chat's turns, only how to read them."""
    links = links_of(payload)
    if not links:
        return payload
    bare = [
        SentLink(link.kind, link.id, link.title, "", link.outside, link.at, link.turns)
        if link.kind == "chat"
        else link
        for link in links
    ]
    return {**payload, "links": [to_plain(link) for link in bare]}


def _shown(link: SentLink) -> str:
    if link.kind == "fact":
        wrapper = {
            "from": f"memory {link.id}",
            "note": linked_fact(),
            "outside_text" if link.outside else "text": link.shown,
        }
        return json.dumps(wrapper, ensure_ascii=False)
    if link.kind == "artifact":
        wrapper = {
            "from": f"artifact {link.id}",
            "outside_text" if link.outside else "title": link.title,
            "note": linked_artifact(),
        }
        return json.dumps(wrapper, ensure_ascii=False)
    if link.kind == "job":
        wrapper = {
            "from": f"job {link.id}",
            "note": linked_job(),
            "outside_text" if link.outside else "name": link.shown,
        }
        return json.dumps(wrapper, ensure_ascii=False)
    wrapper = {
        "from": f"chat {link.id}",
        "name": link.title,
        "note": linked_chat(link.turns, link.full_from, bool(link.shown)),
    }
    if link.shown:
        wrapper["outside_text"] = link.shown
    return json.dumps(wrapper, ensure_ascii=False)
