"""The front of a session's prompts: the run's front, and the session's own texts.

Pure. They are its list of skills, its memory index and, once two models have
answered in it, a text that says so. The list and the index are those saved at
the session's first run, so the front is the same at every step of the session
that one model answers, whatever is saved to memory or made a skill during it.
A chat that is kept on this Mac, or sent out, gets the other index with its
next run, and one that was summed up gets the skills it was told of since.
"""

import dataclasses
from collections.abc import Sequence

from lamplighter.core.event_types import MODEL_REQUEST, MODEL_RESPONSE
from lamplighter.core.memory_snapshot import index_of_newest_run
from lamplighter.core.prompt_front import Front, switch_text, with_skills
from lamplighter.core.reductions import reductions_in_force
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import final_text
from lamplighter.core.route_table import NamedModel
from lamplighter.core.skill_news import skills_known, skills_told
from lamplighter.ports import Event, from_stored


def session_front(front: Front, events: Sequence[Event]) -> Front:
    """Give `front` with the session's own skills index and memory index.

    The skills index takes the place of the run's. The memory index comes last,
    and an empty one adds nothing. A session with no snapshot gets `front` as it is.
    """
    index = index_of_newest_run(events)
    if index is None:
        return front
    texts = front.system
    # A summary took the messages below its cut out of the chat, and the news of
    # skills with them. The chat is read again then anyway, so the list may change.
    cut = reductions_in_force(events).cut
    kept_here = index.payload.get("kept_here") is True
    skills = skills_known(skills_told(events), kept_here, cut)
    if skills is not None:
        texts = with_skills(texts, skills)
    text = _index_of(events)
    return dataclasses.replace(front, system=(*texts, text) if text else texts)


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
