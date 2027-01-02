"""The day, the email, the calendar and the web of the people who set up made-up checks.

It is always Tuesday 14 July 2026, 13:00, when a chat or a look begins.
"""

import dataclasses
import json
import os
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

from lamplighter.adapters import SystemClock
from lamplighter.adapters.builtin_tools import WebAccess
from lamplighter.adapters.sqlite import SqliteJobLedger, SqliteJobStore
from lamplighter.app.chat import run_spec
from lamplighter.app.code_revision import REPO_ROOT, code_revision
from lamplighter.app.job_tools import tools_on_jobs
from lamplighter.app.job_tools_parts import JobToolsParts
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.app.model_set import ModelSet
from lamplighter.core import asking_run_spec
from lamplighter.core.connector_grant import account_tools
from lamplighter.core.model_called import NamedModel
from lamplighter.ports import Failure, WebHit, WebHits
from tests.any_page import any_page
from tests.any_skill import any_skill
from tests.builtin_kit import PAGE_ADDRESS
from tests.live.account_worlds import Json, World, as_data, refused
from tests.live.connected_worlds import ConnectedWorlds
from tests.live.live_chat import LiveChat
from tests.live.test_account_jobs import connect
from tests.live.test_job_endings import GivesWay
from tests.no_places import no_places
from tests.sqlite.helpers import opened

BEGINS = datetime(2026, 7, 14, 13, tzinfo=UTC)
_EVENT = re.compile(r"\w{3} (\d+) July (\d\d:\d\d)-(\d\d:\d\d) (.+)")


class ThatDay(SystemClock):
    """The machine's clock, moved so that it begins on the made-up day."""

    def __init__(self) -> None:
        self._moved = BEGINS - datetime.now(UTC)

    def now(self) -> datetime:
        """Give the time of the made-up day, which goes on as real time does."""
        return super().now() + self._moved


@dataclass(frozen=True)
class Mail:
    """One made-up email. `sender` is as a mail server gives it, address and all."""

    id: str
    sender: str
    subject: str
    text: str


def mails_of(lines: Sequence[str]) -> tuple[Mail, ...]:
    """Read lines of a sender, a subject and a text, or of a sender and a text."""
    return tuple(_mail(number, line) for number, line in enumerate(lines, 1))


def _mail(number: int, line: str) -> Mail:
    sender, *subject, text = line.split(" | ")
    if "@" not in sender:
        name = re.sub(r"[^a-z]+", "-", sender.casefold()).strip("-")
        sender = f"{sender} <hello@{name}.example>"
    # An email without a subject of its own begins with its first words.
    about = subject[0] if subject else " ".join(text.split()[:5])
    return Mail(f"mail{number}", sender, about, text)


def mailbox(mails: Sequence[Mail]) -> World:
    """Answer as Google's mail server does, with these emails.

    Any search finds them all, so that what is measured is what the model makes of
    them and not how it writes a query.
    """
    held = {mail.id: mail for mail in mails}

    def answer(name: str, sent: Json) -> Json:
        if name == "search_threads":
            found = [
                {"id": mail.id, "messages": [_shown(mail, whole=False)]}
                for mail in mails
            ]
            return as_data({"threads": found} if found else {})
        if name in ("get_thread", "get_message"):
            mail = held.get(str(sent.get("threadId") or sent.get("messageId")))
            if mail is None:
                return refused("Requested entity was not found.")
            whole = _shown(mail, whole=True)
            is_thread = name == "get_thread"
            return as_data({"id": mail.id, "messages": [whole]} if is_thread else whole)
        if name == "list_labels":
            return as_data({"labels": [{"id": "INBOX", "name": "INBOX"}]})
        return as_data({})

    return answer


def _shown(mail: Mail, *, whole: bool) -> Json:
    shown = {
        "id": mail.id,
        "sender": mail.sender,
        "subject": mail.subject,
        "snippet": mail.text[:80],
        "date": BEGINS.isoformat(),
    }
    return {**shown, "plaintextBody": mail.text} if whole else shown


def calendar(entries: Sequence[str], shared: Sequence[str] = ()) -> World:
    """Answer as Google's calendar server does, with entries of the made-up week.

    `shared` are the addresses of others whose calendar is there too, with no entry.

    An entry reads "Wed 15 July 12:30-13:30 Lunch". One of whole days has no times.
    """
    events = [_event(number, entry) for number, entry in enumerate(entries)]

    def answer(name: str, sent: Json) -> Json:
        if name == "list_calendars":
            own = {"id": "primary", "summary": "Nina Park"}
            others = [{"id": each, "summary": each} for each in shared]
            return as_data({"calendars": [own, *others]})
        if sent.get("calendarId") in shared:
            return as_data({"events": []} if name == "list_events" else {})
        # Every entry is within a few days, so none is left out by its time.
        return as_data({"events": events} if name == "list_events" else {})

    return answer


def _event(number: int, entry: str) -> Json:
    timed = _EVENT.fullmatch(entry)
    if timed is None:
        return {"id": f"event{number}", "summary": entry}
    day, start, end, title = timed.groups()
    at = f"2026-07-{int(day):02}T"
    return {
        "id": f"event{number}",
        "summary": title,
        "start": {"dateTime": f"{at}{start}:00Z"},
        "end": {"dateTime": f"{at}{end}:00Z"},
    }


class _FindsAll:
    """A search that gives every made-up page for any query. Satisfies WebSearch."""

    def __init__(self, hits: Sequence[WebHit]) -> None:
        self._hits = tuple(hits)

    async def search(self, query: str, most: int) -> WebHits | Failure:
        """Give up to `most` of the pages, in the order they are written in."""
        del query
        return WebHits("made-up", self._hits[:most])


def web_of(lines: Sequence[str]) -> WebAccess:
    """Give a web that holds these pages alone: an address, a title and a text."""
    hits = [WebHit(*line.split(" | ")) for line in lines]
    pages = {_place(httpx.URL(hit.url)): hit for hit in hits}

    async def resolve(host: str, port: int) -> tuple[str, ...]:
        del host, port
        return (PAGE_ADDRESS,)

    def answer(request: httpx.Request) -> httpx.Response:
        # The request goes to a number, and names its site in a header.
        asked = httpx.URL(f"https://{request.headers['host']}{request.url.path}")
        hit = pages.get(_place(asked))
        if hit is None:
            return httpx.Response(404, stream=httpx.ByteStream(b"No such page."))
        page = f"<html><title>{hit.title}</title><body><p>{hit.text}</p></body></html>"
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            stream=httpx.ByteStream(page.encode()),
        )

    return WebAccess(resolve, lambda: httpx.MockTransport(answer), _FindsAll(hits))


def _place(url: httpx.URL) -> str:
    return f"{url.host.removeprefix('www.')}{url.path.rstrip('/')}"


def worlds_with(
    mails: Sequence[Mail], entries: Sequence[str] = (), shared: Sequence[str] = ()
) -> ConnectedWorlds:
    """Connect the made-up accounts, with this email and this calendar in them."""
    given = os.environ.get("LAMPLIGHTER_MEASURE_DEFINITIONS")
    instead = {"gmail": mailbox(mails), "calendar": calendar(entries, shared)}
    folder = None if given is None else Path(given)
    return ConnectedWorlds(folder, BEGINS, instead)


def connect_with_checks(chat: LiveChat, worlds: ConnectedWorlds) -> SqliteJobStore:
    """Give the chat the accounts and every tool on jobs, and give its saved jobs."""
    connect(chat, worlds, None)
    sets = worlds.sets()
    connection = opened(Path(chat.config.store.dir) / "state.db")
    saved = SqliteJobStore(connection)
    parts = JobToolsParts(
        folder=Path(chat.config.store.dir),
        saved=saved,
        ledger=SqliteJobLedger(connection),
        log=chat.stores.log,
        clock=chat.clock,
        account_tools=lambda kept_here: account_tools(sets, kept_here),
        skill_problem=any_skill,
        page_to_keep=any_page,
        places=no_places,
        asker="kept_run",
        starts_here=_starts_here,
        models=_no_models,
        phone_paired=lambda: False,
    )
    tools = chat.tooling.tools
    for each in tools_on_jobs(parts, lambda: "UTC"):
        tools = JoinedTools(tools, each)
    chat.tooling = dataclasses.replace(chat.tooling, tools=tools)
    revision = code_revision(REPO_ROOT)
    spec = run_spec(chat.config, chat.tooling, revision, kept_here=False)
    chat.spec = asking_run_spec(spec)
    return saved


async def _no_models() -> tuple[NamedModel, ...]:
    return ()


async def _starts_here(model: str | None) -> bool | Failure:
    del model
    return True


def idle_models(chat: LiveChat) -> ModelSet:
    """Give the chat's models, asked only while their server has nothing else to do."""
    models = chat.recorded()[0]
    server = os.environ["LAMPLIGHTER_MEASURE_URL"]
    clients = {name: GivesWay(live, server) for name, live in models.clients.items()}
    return dataclasses.replace(models, clients=clients)


def measured[T](
    out: Path,
    cases: Sequence[T],
    place: Path,
    one: Callable[[Path, T], dict[str, object]],
    until: float,
) -> list[dict[str, object]]:
    """Carry out each case in a folder of its own, and keep a line for each in `out`.

    A stopped run goes on after its last case, as long as the machine's clock is
    before `until`.
    """
    lines = out.read_text("utf-8").splitlines() if out.exists() else []
    rows: list[dict[str, object]] = [json.loads(line) for line in lines]
    for number, case in enumerate(cases):
        if number < len(lines) or SystemClock().monotonic() > until:
            continue
        folder = place / str(number)
        folder.mkdir()
        row = one(folder, case)
        # A run the server never answered says nothing about the model.
        assert row["ended"] != "failed", row
        rows.append(row)
        with out.open("a", encoding="utf-8") as file:
            file.write(json.dumps(row) + "\n")
    print(f"{len(rows)} of {len(cases)} cases")
    return rows


def minutes_from_now(minutes: float) -> float:
    """Give the reading of the machine's clock after so many minutes."""
    return SystemClock().monotonic() + timedelta(minutes=minutes).total_seconds()
