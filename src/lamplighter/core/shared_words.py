"""What a call that reads the web would send that you never said it could.

What you typed may go out: you chose to say it. So may what a page or a
search gave, since it is on the web already, and what you said yes to
sending. Everything else the model has read is private: your files, those you
added to a message too, your saved facts, your mail, your other chats, what
you linked in a message, a message you forwarded and your standing
instructions.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import chain
from typing import cast
from urllib.parse import unquote_plus

from lamplighter.core import event_types
from lamplighter.core.answered_comment import answered_in
from lamplighter.core.policy import PRIVATE_DETAIL, WEB_READS
from lamplighter.core.private_detail import PrivateDetail, unshared_details
from lamplighter.core.private_names import may_be_names
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import OpenCall, RunView
from lamplighter.core.session_files import files_of
from lamplighter.core.session_links import links_of
from lamplighter.core.skill_news import skills_told
from lamplighter.core.sub_run_kinds import READ_PAGES, RESEARCH
from lamplighter.core.user_message import (
    about_of,
    before_of,
    is_typed,
    picked_in,
)
from lamplighter.ports import (
    Event,
    Failure,
    JsonObject,
    JsonValue,
    NameFinder,
    read_output_id,
)

# A child of these kinds has read nothing but its brief and the web, and its
# brief was checked as the call that started it.
_HOLDS_NOTHING_PRIVATE = (READ_PAGES, RESEARCH)


@dataclass(frozen=True, slots=True)
class Leaving:
    """The private details a call would send, and those already held back.

    `held_back` are the details an earlier call of the open run was
    refused for. A second call with one of them is put to you. `unread`
    says why the names in the call could not be looked for, or is None.
    `carried_over` says what a change takes from one account into an
    organization's, as `carried_over.py` finds it. `page_given` says that the
    address it fetches was given to the run, as `page_given.py` finds it.
    """

    details: tuple[PrivateDetail, ...] = ()
    held_back: tuple[str, ...] = ()
    unread: Failure | None = None
    carried_over: str | None = None
    page_given: bool = False


async def leaving(
    call: OpenCall,
    events: Sequence[Event],
    view: RunView,
    spec: RunSpec,
    finder: NameFinder | None,
) -> Leaving:
    """Give what the call would send that is private, read from the session's events.

    Only a call that reads the web is looked at. A connector's call goes
    to an account of yours, and a change others can see asks by itself.
    With no `finder`, no name is looked for.
    """
    if call.call.name not in WEB_READS or spec.sub_run_kind in _HOLDS_NOTHING_PRIVATE:
        return Leaving()
    sources = words_of(events, view, spec)
    sent = _sent_text(call.call.arguments or {})
    shared = [_every_reading(text) for text in sources.shared]
    private = [_every_reading(text) for text in sources.private]
    held_back = tuple(sources.held_back)
    found = unshared_details(sent, shared, private)
    # `grant.hollis@example.com` holds the name too, which says nothing more.
    told = [*shared, *(detail.text for detail in found)]
    runs = may_be_names(sent, told, private)
    if finder is None or not runs:
        return Leaving(found, held_back)
    people = await finder.people_in(runs)
    if isinstance(people, Failure):
        return Leaving(found, held_back, people)
    full = dict.fromkeys(name for name in people if " " in name)
    names = (PrivateDetail("name", name) for name in full)
    return Leaving((*found, *names), held_back)


def _sent_text(arguments: JsonObject) -> str:
    texts = (value for value in arguments.values() if isinstance(value, str))
    return "\n".join(_every_reading(text) for text in texts)


def _every_reading(text: str) -> str:
    # A site reads `priya%40example.com` as an email address. A search or a
    # brief may hold a page's address too, and a page that sends you on to
    # another writes that one's address inside its own, encoded again.
    once = unquote_plus(text)
    return "\n".join(dict.fromkeys((text, once, unquote_plus(once))))


class SessionWords:
    """The words of a session, each text put with those that may go out or not.

    `shared` are the texts whose words may go out: what you typed, and what
    the web gave. `private` are all the others the model has read.
    """

    def __init__(self, private: list[str], run_id: str | None) -> None:
        self.shared: list[str] = []
        self.private = private
        self.held_back: list[str] = []
        self._run_id = run_id
        self._intents: dict[str, JsonObject] = {}
        self._asked: dict[JsonValue, list[str]] = {}
        # The hash of each web result that was cut and saved whole.
        self._web_outputs: set[JsonValue] = set()

    def read(self, event: Event) -> None:
        """Put the texts of one event with the others."""
        payload = event.payload
        match event.type:
            case event_types.USER_MESSAGE:
                self._read_message(payload)
                self._read_skills(event)
            case event_types.MEMORY_SNAPSHOT:
                self._put(False, payload)
                self._read_skills(event)
            case event_types.APPROVAL_ASKED:
                self._asked[payload.get("approval_id")] = _details(payload)
            case event_types.TOOL_INTENT:
                self._intents[event.event_id] = payload
                if payload.get("rule_id") == PRIVATE_DETAIL:
                    self.shared += self._asked.get(payload.get("approval_id"), [])
            case event_types.TOOL_RESULT:
                self._read_result(event)
            case _:
                pass

    def _read_message(self, payload: JsonObject) -> None:
        # A repair's first message quotes the reply it repairs.
        typed = is_typed(payload) and payload.get("repair") is None
        self._put(typed, payload)
        # The answers you pressed are a model's words, whatever you typed beside them.
        self._put(False, {"text": "\n".join(picked_in(payload))})
        about = about_of(payload)
        if about is not None and about.words is not None:
            # A saved fact's words, which you did not type here.
            self._put(False, {"text": about.words})
        for told in answered_in(payload):
            # Your comment you typed. The rest a model wrote or read.
            self._put(True, {"text": told.words})
            names = (told.title, told.part or "", told.answer)
            self._put(False, {"text": "\n".join(names)})
        for sent in files_of(payload):
            # What more a tool reads of it is a result of its own.
            self._put(False, {"text": f"{sent.file.name}\n{sent.shown}"})
        before = before_of(payload)
        if before is not None:
            # Your words in it were typed in another chat.
            self._put(False, {"text": f"{before.told}\n{before.said}"})
        for link in links_of(payload):
            self._put(False, {"text": f"{link.title}\n{link.shown}"})

    def _read_skills(self, event: Event) -> None:
        # One that was taken out since is in none of the run's own system texts.
        told = skills_told([event])
        listed = [skills for _, skills in told.at_start.values()]
        for skill in chain(*listed, *(news.now for _, news in told.news)):
            self._put(False, {"text": f"{skill.name}\n{skill.description}"})

    def _read_result(self, event: Event) -> None:
        intent = self._intents.get(event.cause or "", {})
        web = _from_the_web(intent) or self._more_of_a_page(intent)
        self._put(web, event.payload)
        whole = event.payload.get("full_output")
        if web and isinstance(whole, dict):
            self._web_outputs.add(whole.get("sha256"))
        if event.run_id == self._run_id:
            self.held_back += _details(event.payload)

    def _more_of_a_page(self, intent: JsonObject) -> bool:
        named = read_output_id(str(intent.get("target")))
        if intent.get("name") != "read_output" or named is None:
            return False
        return named[0] in self._web_outputs

    def _put(self, may_go_out: bool, payload: JsonObject) -> None:
        (self.shared if may_go_out else self.private).append(shown_words(payload))


def words_of(events: Sequence[Event], view: RunView, spec: RunSpec) -> SessionWords:
    """Give every text the model was shown in the session, but for its own."""
    words = SessionWords(list(spec.system_texts), view.run_id)
    for event in events:
        words.read(event)
    return words


def _from_the_web(intent: JsonObject) -> bool:
    if intent.get("name") not in WEB_READS:
        return False
    # A reader that used your sign-in on a site read your pages there.
    brief = intent.get("sub_run")
    settings = brief.get("settings") if isinstance(brief, dict) else None
    return not isinstance(settings, dict) or settings.get("site") is None


def _details(payload: JsonObject) -> list[str]:
    saved = payload.get("private_details")
    return cast(list[str], saved) if isinstance(saved, list) else []


def shown_words(payload: JsonObject) -> str:
    """Give a message's or a result's text, without the wrapper outside text has."""
    text = payload.get("text")
    if not isinstance(text, str):
        return ""
    # Outside text is saved as JSON, in which a line's end is the two
    # characters `\n`: read as it is, the n would join the next line's word.
    try:
        wrapped = cast(JsonValue, json.JSONDecoder().raw_decode(text)[0])
    except (ValueError, RecursionError):
        return text
    inner = wrapped.get("outside_text") if isinstance(wrapped, dict) else None
    return inner if isinstance(inner, str) else text
