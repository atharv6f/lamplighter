"""The front of a session's prompts: the run's front, and the session's own texts.

Pure. They are its memory index and, once two models have answered in it,
a text that says so. The index is the one saved at the session's first run,
so the front is the same at every step of the session that one model
answers, whatever is saved to memory during it. A chat that is kept on
this Mac, or sent out, gets the other index with its next run.
"""

import dataclasses
from collections.abc import Sequence

from lamplighter.core.event_types import MODEL_REQUEST, MODEL_RESPONSE
from lamplighter.core.memory_snapshot import index_of_newest_run
from lamplighter.core.prompt_front import Front, switch_text
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import final_text
from lamplighter.core.route_table import NamedModel
from lamplighter.ports import Event, from_stored


def session_front(front: Front, events: Sequence[Event]) -> Front:
    """Give `front` with the session's memory index as its last system text.

    A session with no snapshot, or whose snapshot has an empty text, gets
    `front` as it is.
    """
    text = _index_of(events)
    if not text:
        return front
    return dataclasses.replace(front, system=(*front.system, text))


def after_a_switch(front: Front, events: Sequence[Event], model: NamedModel) -> Front:
    """Give `front` with a last text on the switch, if another model replied before.

    A session only `model` answered gets `front` as it is. The text comes
    after all the others, so what the session shares with others stays first.
    A model that takes over again gets it too, from then on: that changes its
    front once, and its server reads the chat again once.
    """
    if not _another_replied(events, model.profile.model):
        return front
    return dataclasses.replace(front, system=(*front.system, switch_text(model)))


def shared_texts(front: Front, events: Sequence[Event], model: NamedModel) -> int:
    """Give how many system texts of a session's `front` every session has.

    They are all but the session's own: its memory index, and what it says
    of a switch of models.
    """
    own = (_index_of(events), switch_text(model))
    return sum(text not in own for text in front.system)


def _another_replied(events: Sequence[Event], model: str) -> bool:
    # Only a reply with words can give another model's name, so a model that
    # was asked and was down is not counted.
    asked: object = None
    for event in events:
        if event.type == MODEL_REQUEST:
            asked = event.payload.get("model")
        elif (
            event.type == MODEL_RESPONSE
            and asked not in (None, model)
            and final_text(from_stored(Reply, event.payload))
        ):
            return True
    return False


def _index_of(events: Sequence[Event]) -> str:
    index = index_of_newest_run(events)
    if index is None:
        return ""
    text = index.payload.get("text")
    if not isinstance(text, str):
        raise ValueError("a memory_snapshot has no text")
    return text
