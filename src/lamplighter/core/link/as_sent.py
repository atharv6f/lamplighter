"""The fields of a record that hold the service's state now, filled as it is sent.

The fold holds only what the log says, so a change replayed to a client
that catches up carries each of these as it is at the replay. Every
record leaves the service through here: on a read, on the stream and in
a signal.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace

from lamplighter.core.authentication import level_now
from lamplighter.core.link.session_fold import SessionFold
from lamplighter.core.link.session_state import StateFacts, session_state
from lamplighter.core.signed_texts import always_text, question_text, read_only_text
from lamplighter.ports import approval_code
from lamplighter.ports import owner_records as records


@dataclass(frozen=True, slots=True)
class Now:
    """The service's state now, as the records sent need it.

    `states` holds the state of each session a record names, from
    `session_state`. `proofs` are the kinds of proof the service takes now
    for a yes that needs the stronger confirmation, and `asked_at` is your
    setting for when a yes does.
    """

    states: Mapping[records.SessionId, records.SessionState]
    proofs: tuple[records.ProofKind, ...] = ()
    asked_at: records.Authentication = "sensitive"


@dataclass(frozen=True, slots=True)
class ServiceNow:
    """What the service holds now that the records sent are filled from.

    `safe` is whether it runs in safe mode. `waiting` names the sessions
    that have a message in the inbox no run has taken, and `carried` the
    sessions a lane carries now. `proofs` are the kinds of proof it takes
    now for a yes that needs the stronger confirmation, and `asked_at` is your
    setting for when a yes does.
    """

    safe: bool
    waiting: frozenset[records.SessionId]
    carried: frozenset[records.SessionId]
    proofs: tuple[records.ProofKind, ...]
    asked_at: records.Authentication = "sensitive"


def now_of(service: ServiceNow, folds: Iterable[SessionFold]) -> Now:
    """Give the state now of each session these folds hold, for the records sent.

    A session before its first event has a state too: its message waits.
    """
    states: dict[records.SessionId, records.SessionState] = {
        fold.session_id: _state_of(service, fold) for fold in folds
    }
    return Now(states=states, proofs=service.proofs, asked_at=service.asked_at)


def _state_of(service: ServiceNow, fold: SessionFold) -> records.SessionState:
    run = fold.run
    facts = StateFacts(
        safe=service.safe,
        waiting=fold.session_id in service.waiting,
        carried=fold.session_id in service.carried,
        asking=fold.question is not None,
        working=run is not None and run.ended_at is None,
    )
    return session_state(facts)


def as_sent(change: records.Change, now: Now) -> records.Change:
    """Give one change of the stream with its fields that are about now."""
    if isinstance(change, records.SessionChange):
        return replace(change, session=session_as_sent(change.session, now))
    if isinstance(change, records.ItemChange) and isinstance(
        change.item, records.Question
    ):
        return replace(change, item=question_as_sent(change.item, now))
    return change


def session_as_sent(session: records.Session, now: Now) -> records.Session:
    """Give a session's record with its state now."""
    return replace(session, state=now.states[session.id])


def waiting_as_sent(
    waiting: records.WaitingMessage, now: Now
) -> records.WaitingMessage:
    """Give a waiting message with its session's state, and kept while safe mode is.

    Safe mode keeps a waiting message exactly when it keeps its session.
    """
    session = session_as_sent(waiting.session, now)
    message = replace(waiting.message, kept=session.state == "kept")
    return records.WaitingMessage(session=session, message=message)


def question_as_sent(question: records.Question, now: Now) -> records.Question:
    """Give a question with its level under your setting, and the proofs a yes takes.

    A question a press answers takes no proof, and an ended one takes no
    answer. The text a signature signs is the confirmation's form of
    `core/signed_texts.py`: the question's id, the word `yes`, its `shown`
    hash and its expiry, under the fixed first line. The code is worked out
    from the question's id, as for every channel.
    """
    is_open = question.ending is None
    level = level_now(question.level, now.asked_at) if is_open else question.level
    accepts = now.proofs if is_open and level == "strong" else ()
    always = question.always if is_open else None
    accepts_always = None if always is None else _for_always(now)
    sign = (
        question_text(question.id, question.shown, question.expires_at)
        if "signature" in accepts
        else None
    )
    sign_always = (
        always_text(question.id, question.shown, question.expires_at, always)
        if always is not None and "signature" in (accepts_always or ())
        else None
    )
    less = question.opens is not None and question.opens.access == "change"
    asked = (question.id, question.shown, question.expires_at)
    sign_read_only = read_only_text(*asked) if sign is not None and less else None
    code = approval_code(question.id) if "code" in accepts else None
    return replace(
        question,
        level=level,
        accepts=accepts,
        accepts_always=accepts_always,
        sign=sign,
        sign_always=sign_always,
        sign_read_only=sign_read_only,
        code=code,
    )


def _for_always(now: Now) -> tuple[records.ProofKind, ...]:
    # A rule that lasts gives more power, whatever the call itself takes. The
    # code is for a channel with no touch, where no rule can be added.
    if level_now("strong", now.asked_at) != "strong":
        return ()
    return tuple(kind for kind in now.proofs if kind != "code")
