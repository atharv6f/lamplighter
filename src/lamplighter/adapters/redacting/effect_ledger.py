"""An effect ledger that scrubs the secrets in use out of every effect it saves."""

import dataclasses

from lamplighter.adapters.redacting.forms import Redaction
from lamplighter.ports import (
    Action,
    Begun,
    Effect,
    EffectLedger,
    EffectResult,
    Failure,
    JsonObject,
    Outcome,
)

_STORE = "effect ledger"


class RedactingEffectLedger:
    """Scrubs each text of an effect, then saves it in `inner`. Satisfies EffectLedger.

    A second `begin` of one action is scrubbed the same way as the first,
    so the ledger's check that the two are the same still holds.
    """

    def __init__(self, inner: EffectLedger, redaction: Redaction) -> None:
        """Save into `inner`, with the forms of `redaction` taken out."""
        self._inner = inner
        self._redaction = redaction

    async def begin(
        self, action: Action, probe: JsonObject | None, undo: JsonObject | None
    ) -> Begun | Failure:
        """Save the intent, its arguments, target and recipes scrubbed."""
        args = self._redaction.json(_STORE, action.args)
        if isinstance(args, Failure):
            return args
        target = self._redaction.text(_STORE, action.target)
        if args is not action.args or target is not action.target:
            action = dataclasses.replace(action, args=args, target=target)
        scrubbed_probe = self._optional(probe)
        if isinstance(scrubbed_probe, Failure):
            return scrubbed_probe
        scrubbed_undo = self._optional(undo)
        if isinstance(scrubbed_undo, Failure):
            return scrubbed_undo
        return await self._inner.begin(action, scrubbed_probe, scrubbed_undo)

    async def finish(self, effect_id: int, result: EffectResult) -> None | Failure:
        """Save how the action ended, its output, recipe and external id scrubbed."""
        output = self._redaction.json(_STORE, result.output)
        if isinstance(output, Failure):
            return output
        undo = self._optional(result.undo)
        if isinstance(undo, Failure):
            return undo
        external_id = result.external_id
        if external_id is not None:
            external_id = self._redaction.text(_STORE, external_id)
        same = (
            output is result.output
            and undo is result.undo
            and external_id is result.external_id
        )
        if not same:
            result = dataclasses.replace(
                result, output=output, undo=undo, external_id=external_id
            )
        return await self._inner.finish(effect_id, result)

    async def resolve(self, effect_id: int, outcome: Outcome) -> None | Failure:
        """Save how the effect was settled, its evidence scrubbed."""
        evidence = self._redaction.json(_STORE, outcome.evidence)
        if isinstance(evidence, Failure):
            return evidence
        if evidence is not outcome.evidence:
            outcome = dataclasses.replace(outcome, evidence=evidence)
        return await self._inner.resolve(effect_id, outcome)

    async def mark_undone(self, effect_id: int, by: int) -> None | Failure:
        """Pass the mark on to `inner`: it holds two ids and no text."""
        return await self._inner.mark_undone(effect_id, by)

    async def unresolved(self) -> tuple[Effect, ...] | Failure:
        """Give what `inner` gives."""
        return await self._inner.unresolved()

    async def effects_of(self, session_id: str) -> tuple[Effect, ...] | Failure:
        """Give what `inner` gives: what it holds was scrubbed when saved."""
        return await self._inner.effects_of(session_id)

    async def effect(self, effect_id: int) -> Effect | None | Failure:
        """Give what `inner` gives: what it holds was scrubbed when saved."""
        return await self._inner.effect(effect_id)

    async def went_out(
        self, before: int | None, limit: int
    ) -> tuple[Effect, ...] | Failure:
        """Give what `inner` gives: what it holds was scrubbed when saved."""
        return await self._inner.went_out(before, limit)

    def _optional(self, value: JsonObject | None) -> JsonObject | None | Failure:
        return None if value is None else self._redaction.json(_STORE, value)
