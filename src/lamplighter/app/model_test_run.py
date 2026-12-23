"""Asks a model on this Mac one question of its test, as a chat would ask it.

The chat is a real run of the agent, with its own prompt and tools, in a
store that is thrown away with it. Only the web is made up: a search gives
the one page written for the question, so nothing leaves this Mac.
"""

import dataclasses
import html
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx

from lamplighter.adapters.builtin_tools import WebAccess
from lamplighter.app.app_models import entry_fields, free_name, label_of
from lamplighter.app.chat import Tooling
from lamplighter.app.config import Config
from lamplighter.app.memory_probe import ProbeParts, asked_once
from lamplighter.app.model_settings import LABEL, MODEL_FILE, ModelEntry, read_models
from lamplighter.app.model_test_questions import Question
from lamplighter.app.own_context import NOTHING_OF_YOURS
from lamplighter.core import Route, probe_answer, run_summary
from lamplighter.ports import (
    BlobStore,
    Failure,
    FoundModel,
    FoundServer,
    WebHit,
    WebHits,
)

# A question needs one search and a few sentences, so a chat that goes on and
# on is cut long before the limits your own chats have.
_MOST_STEPS = 10
_MOST_SECONDS = 180
_MOST_OUTPUT = 4_000
# An address of the public web, since the web tools refuse any other. Nothing
# connects to it: the page is given from here.
_MADE_UP_IP = "93.184.215.14"


@dataclass(frozen=True)
class ModelTestParts:
    """What a test's chats are built from.

    `probe` builds a chat in a store of its own. `tooling` builds its tools
    with the web it is given, in place of the closed web of `probe`. `config`
    is the settings the service started with.
    """

    probe: ProbeParts
    tooling: Callable[[Config, WebAccess], Callable[[BlobStore], Tooling]]
    config: Config


async def reply_to(
    parts: ModelTestParts, config: Config, question: Question, folder: Path
) -> str | Failure:
    """Give the model's reply to one question, empty when it came to none.

    A failure when the model did not answer, or a store failed.
    """

    def tooling(own: Config) -> Callable[[BlobStore], Tooling]:
        return parts.tooling(own, web_with(question))

    probe = dataclasses.replace(parts.probe, tooling=tooling)
    events = await asked_once(probe, config, folder, question.text)
    if isinstance(events, Failure):
        return events
    ended = run_summary(events)
    if ended is None or ended.reason == "failed":
        return Failure("unavailable", "none", "The model did not answer.", "model_test")
    # A run cut at a limit ends with the harness's words, which are no reply.
    return probe_answer(events).reply if ended.reason == "done" else ""


def config_for(
    config: Config, server: FoundServer, model: FoundModel, memory_bytes: int
) -> Config:
    """Give the settings a model is tested with: yours, with this one model.

    Nothing of your own folder and no memory is in them, so a reply holds
    nothing of yours.
    """
    entry = _entry(server, model, memory_bytes)
    run = dataclasses.replace(
        config.run,
        max_steps=min(config.run.max_steps, _MOST_STEPS),
        max_seconds=min(config.run.max_seconds, _MOST_SECONDS),
        model_max_output=min(config.run.model_max_output, _MOST_OUTPUT),
    )
    return dataclasses.replace(
        config,
        models=(entry,),
        routes=(Route(id="default", when="always", models=(entry.name,)),),
        run=run,
        own=NOTHING_OF_YOURS,
    )


def web_with(question: Question) -> WebAccess:
    """Give a web that holds the question's page and nothing else."""

    async def resolve(host: str, port: int) -> tuple[str, ...]:
        del host, port
        return (_MADE_UP_IP,)

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path != httpx.URL(question.address).path:
            return _page(404, "Not found", "There is no page here.")
        return _page(200, question.title, question.page)

    return WebAccess(
        resolve=resolve,
        transport=lambda: httpx.MockTransport(answer),
        search=_OnePage(question),
    )


def _page(status: int, title: str, text: str) -> httpx.Response:
    page = f"<html><title>{html.escape(title)}</title><p>{html.escape(text)}</p></html>"
    # As a stream, since the web tools read a page piece by piece.
    return httpx.Response(
        status,
        headers={"content-type": "text/html; charset=utf-8"},
        stream=httpx.ByteStream(page.encode()),
    )


class _OnePage:
    """Finds the question's page, whatever it is asked. Satisfies WebSearch."""

    def __init__(self, question: Question) -> None:
        self._question = question

    async def search(self, query: str, most: int) -> WebHits | Failure:
        del query, most
        asked = self._question
        return WebHits("Web", (WebHit(asked.address, asked.title, asked.page),))


def _entry(server: FoundServer, model: FoundModel, memory_bytes: int) -> ModelEntry:
    label = label_of(model)
    fields = entry_fields(server.kind, model, free_name(label, ()), memory_bytes)
    place = (
        {MODEL_FILE: model.name}
        if server.kind == "lamplighter"
        else {"base_url": server.address}
    )
    [entry] = read_models([{**fields, LABEL: label, **place}])
    return entry
