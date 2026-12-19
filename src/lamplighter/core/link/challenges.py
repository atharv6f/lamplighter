"""The challenges the service has open: made for one act, checked, used once, or gone.

A challenge is made for one act with one set of arguments, and for the
state of what the act touches at that moment. It lives in memory only: a
restart forgets every challenge, and the client asks again from the start.
"""

from dataclasses import dataclass
from datetime import timedelta

from lamplighter.core.signed_texts import act_text
from lamplighter.ports.clock import Clock, utc_text
from lamplighter.ports.id_source import IdSource
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    Challenge,
    ConfirmLevel,
    MarkedText,
    ProofKind,
    StrongReason,
)

# How long the owner has to confirm. No answer means no.
LIFETIME = timedelta(seconds=120)


@dataclass(frozen=True, slots=True)
class ChallengeAsk:
    """What a challenge says and takes, before it has an id.

    `accepts` is empty for a press, and names the proofs taken now for a
    strong one.
    """

    level: ConfirmLevel
    why: StrongReason | None
    statement: tuple[MarkedText, ...]
    accepts: tuple[ProofKind, ...]


@dataclass(frozen=True, slots=True)
class _Open:
    challenge: Challenge
    args_hash: str
    state: str
    # Read on the clock that only moves forward: setting the Mac's time
    # back must not keep a challenge open past its two minutes.
    deadline: float


class Challenges:
    """The open challenges of one running service."""

    def __init__(self, clock: Clock, ids: IdSource) -> None:
        """Start with none open."""
        self._clock = clock
        self._ids = ids
        self._open: dict[str, _Open] = {}

    def make(
        self, ask: ChallengeAsk, call: str, args_hash: str, state: str
    ) -> Challenge:
        """Open a challenge for the act `call` with these arguments and this state.

        `state` is the mark of what the act touches, as the handler read it.
        """
        self._drop_expired()
        challenge_id = self._ids.new_id()
        expires_at = utc_text(self._clock.now() + LIFETIME)
        deadline = self._clock.monotonic() + LIFETIME.total_seconds()
        # The text a signature signs. The service writes it, so no client
        # builds it: the id, the act, its arguments' hash and the expiry.
        sign = (
            act_text(challenge_id, call, args_hash, expires_at)
            if "signature" in ask.accepts
            else None
        )
        challenge = Challenge(
            id=challenge_id,
            level=ask.level,
            why=ask.why,
            statement=ask.statement,
            accepts=ask.accepts,
            sign=sign,
            expires_at=expires_at,
        )
        self._open[challenge_id] = _Open(challenge, args_hash, state, deadline)
        return challenge

    def check(
        self, challenge_id: str, args_hash: str, state: str
    ) -> Challenge | Refusal:
        """Give the open challenge a confirmation names, or the refusal of it.

        A challenge made for other arguments is a client's bug, and one made
        for another state is out of date: both are dropped, so the owner is
        asked again from the start. The arguments' hash includes the call's
        name, so a confirmation of one act that names another act's
        challenge is a challenge made for other arguments. The challenge
        stays open until `use`.
        """
        self._drop_expired()
        found = self._open.get(challenge_id)
        if found is None:
            return refusal(
                "challenge_gone", "That confirmation has run out or was used."
            )
        if found.args_hash != args_hash:
            del self._open[challenge_id]
            return refusal(
                "bad_request", "That confirmation was made for another request."
            )
        if found.state != state:
            del self._open[challenge_id]
            return refusal(
                "challenge_gone",
                "What this changes moved on since you were asked. Ask again.",
            )
        return found.challenge

    def use(self, challenge_id: str) -> None:
        """Close a challenge whose confirmation was taken, so it answers no more."""
        self._open.pop(challenge_id, None)

    def _drop_expired(self) -> None:
        now = self._clock.monotonic()
        for gone in [key for key, held in self._open.items() if held.deadline <= now]:
            del self._open[gone]
