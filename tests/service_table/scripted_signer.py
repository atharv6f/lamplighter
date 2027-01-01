"""You setting up your key in the app, then saying yes to a strong question with it.

Before the first process your key is in the store's anchor, as the
command you ran put it there, and the key file is empty. So from the
first start a strong yes takes a signature alone, and every hello must
say so. At each start the app connects, says hello, and, until the
service has answered an enrolment, offers the key and enrols it with its
signature over the try. A kill that cut an enrolment's answer off ends
its try, so the app sends it again with the same request id, and starts
over with a new offer, under a new request id, when the service says the
try is gone: the same id would give the first offer's ended try again. Then it
opens its watch after the newest place it applied, as the app keeps it
on disk, and says yes to each question it sees, once, signed with your key
when it is a strong one, and again with the same request id when a kill
cut the answer off.

It reaches the service through the link's own connections in memory, so
it needs no socket.
"""

import asyncio
from dataclasses import dataclass, field
from pathlib import Path

from lamplighter.adapters import JsonKeyFile, made_up_signature
from lamplighter.adapters.store_key_folder import STORE_KEY_FOLDER
from lamplighter.core.event_types import NOTICE_SAVED
from lamplighter.ports import owner_wire
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import NewConnection, OwnerLink, Refusal, Watch
from lamplighter.ports.owner_records import (
    ClientInfo,
    ItemChange,
    KeyEnrollReturns,
    KeyOfferReturns,
    LinkHelloParams,
    LinkHelloReturns,
    Question,
    QuestionAnswerReturns,
    WatchChangesParams,
)
from tests.made_up_keys import KEY, key_id
from tests.store_reading import read_notices

# How many times one connection may start an enrolment over before the
# app gives up, as a service that ends every try would never let you
# finish.
MOST_TRIES = 5


@dataclass
class Signer:
    """You in the app, through every process of a run.

    `offers` counts the offers you made, which names each one's request.
    `enrolling` is the enrolment you sent and whose answer a kill cut
    off, with its signature, and `enrolled` says the service answered an
    enrolment. `pos` is the newest place applied. `answering` holds the
    questions you said yes to whose answer a kill cut off, by id, with
    the text you signed, and `answered` those the service answered.
    `wrong` holds each way the service did what the contract does not say.
    """

    offers: int = 0
    enrolling: tuple[str, str] | None = None
    enrolled: bool = False
    pos: int | None = None
    answering: dict[str, Question] = field(default_factory=dict[str, Question])
    answered: set[str] = field(default_factory=set[str])
    wrong: list[str] = field(default_factory=list[str])


def anchor_your_key(store: Path) -> None:
    """Put your key in the store's anchor, as the command you ran does."""
    folder = store / STORE_KEY_FOLDER
    folder.mkdir(mode=0o700)
    (folder / key_id(KEY)).write_text(KEY + "\n")


async def sign_in_the_app(connect: NewConnection, you: Signer) -> None:
    """Enrol your key, then say yes to strong questions, until the process ends."""
    connection = connect()
    hello = await connection.hello(
        LinkHelloParams(protocols=(1,), client=ClientInfo(name="app", version="1"))
    )
    if not isinstance(hello, LinkHelloReturns):
        you.wrong.append(f"hello was refused: {hello.reason}")
        return
    if hello.proofs != ("signature",):
        you.wrong.append(f"with your key anchored, hello listed {hello.proofs}")
    if not you.enrolled and not await _enrolled(connection, you):
        return
    watch = await connection.watch(you.pos or 0)
    if isinstance(watch, Refusal):
        _ended(you, watch)
        return
    asked: asyncio.Queue[Question] = asyncio.Queue()
    reading = asyncio.ensure_future(_read_questions(watch, you, asked))
    try:
        for question in tuple(you.answering.values()):
            if not await _said_yes(connection, you, question):
                return
        while not reading.done():
            waiting = asyncio.ensure_future(asked.get())
            await asyncio.wait((reading, waiting), return_when=asyncio.FIRST_COMPLETED)
            if not waiting.done():
                waiting.cancel()
                return
            if not await _said_yes(connection, you, waiting.result()):
                return
    finally:
        reading.cancel()


async def _enrolled(connection: OwnerLink, you: Signer) -> bool:
    # Offer the key and enrol it, sending again an enrolment a kill cut
    # off. False once the connection has ended with the enrolment owed.
    for _ in range(MOST_TRIES):
        if you.enrolling is None:
            you.offers += 1
            request_id = f"offer-your-key-{you.offers}"
            offered = await connection.act(
                "key.offer", {"public_key": KEY, "request_id": request_id}
            )
            if isinstance(offered, Refusal):
                return _ended(you, offered)
            read = owner_wire.read_result(KeyOfferReturns, offered)
            assert isinstance(read, KeyOfferReturns), read
            sign = read.enrolment.sign
            you.enrolling = (read.enrolment.id, made_up_signature(KEY, sign))
        enrolment, signature = you.enrolling
        asked: JsonObject = {
            "enrolment": enrolment,
            "signature": signature,
            "request_id": f"enrol-{enrolment}",
        }
        found = await connection.act("key.enroll", asked)
        if isinstance(found, Refusal) and not _answered(found):
            return False
        you.enrolling = None
        if isinstance(found, Refusal):
            if found.reason != "challenge_gone":
                you.wrong.append(f"the enrolment was refused with {found.reason}")
                return False
            continue
        done = owner_wire.read_result(KeyEnrollReturns, found)
        assert isinstance(done, KeyEnrollReturns), done
        if done.key.id != key_id(KEY):
            you.wrong.append(f"the enrolment enrolled {done.key.id}")
        you.enrolled = True
        return True
    you.wrong.append(f"the enrolment did not end in {MOST_TRIES} tries")
    return False


async def _read_questions(
    watch: Watch, you: Signer, asked: asyncio.Queue[Question]
) -> None:
    # Each question you have not said yes to, as the watch shows
    # it, until the connection ends.
    for question in watch.snapshot.questions:
        _seen(you, question, asked)
    while True:
        message = await watch.stream.next()
        if message is None:
            return
        if isinstance(message, WatchChangesParams):
            for change in message.changes:
                if isinstance(change, ItemChange) and isinstance(change.item, Question):
                    _seen(you, change.item, asked)
            you.pos = message.pos


def _seen(you: Signer, question: Question, asked: asyncio.Queue[Question]) -> None:
    # An ended question takes no answer, so it lists no proof.
    if question.ending is not None:
        return
    signed = question.accepts == ("signature",) and question.sign is not None
    if question.level == "strong" and not signed:
        you.wrong.append(
            f"with your key anchored, a strong question took {question.accepts}"
        )
        return
    if question.id not in you.answered and question.answer_waiting is None:
        asked.put_nowait(question)


async def _said_yes(connection: OwnerLink, you: Signer, question: Question) -> bool:
    # Say yes, signed when it takes that. False once the connection has ended
    # with the answer owed.
    if question.id in you.answered:
        return True
    asked: JsonObject = {
        "question": question.id,
        "answer": "yes",
        "shown": question.shown,
        "request_id": f"yes-{question.id}",
    }
    if question.level == "strong":
        assert question.sign is not None
        proof: JsonObject = {
            "kind": "signature",
            "key": key_id(KEY),
            "signature": made_up_signature(KEY, question.sign),
        }
        asked = {**asked, "proof": proof}
    you.answering[question.id] = question
    found = await connection.act("question.answer", asked)
    if isinstance(found, Refusal) and not _answered(found):
        return False
    del you.answering[question.id]
    you.answered.add(question.id)
    if isinstance(found, Refusal):
        # A kill closes a question its run left open, so a yes the kill cut
        # off may find it closed. Any other refusal is wrong.
        if found.reason != "not_open":
            you.wrong.append(f"your yes was refused with {found.reason}")
        return True
    done = owner_wire.read_result(QuestionAnswerReturns, found)
    assert isinstance(done, QuestionAnswerReturns), done
    return True


def _answered(refused: Refusal) -> bool:
    # A refusal that is the service's answer, not the process's end
    # cutting the connection.
    return refused.reason != "not_ready" or refused.effect != "unknown"


def _ended(you: Signer, refused: Refusal) -> bool:
    # A connection the process's end cut is not wrong: the app tries again
    # at the next start. Any other refusal is.
    if _answered(refused):
        you.wrong.append(f"refused with {refused.reason}")
    return False


def signed_wrong(you: Signer, store: Path) -> list[str]:
    """How the key's file and notices differ from one key enrolled once.

    The key file is written before the notice is saved, and a start tells
    the notice a kill left owed, so whatever kills fell, the key is told
    enrolled exactly once and the file holds it alone.
    """
    wrong = list(you.wrong)
    told = [
        event.payload.get("about")
        for event in read_notices(store)
        if event.type == NOTICE_SAVED
        and event.payload.get("notice_kind") == "key_enrolled"
    ]
    if told != [{"key": key_id(KEY)}]:
        wrong.append(f"the key was told enrolled as {told}, not once")
    kept = asyncio.run(JsonKeyFile(store).read())
    if isinstance(kept, tuple) and [key.id for key in kept] != [key_id(KEY)]:
        wrong.append(f"the key file holds {[key.id for key in kept]}")
    elif not isinstance(kept, tuple):
        wrong.append(f"the key file could not be read: {kept.message}")
    return wrong
