"""An act store that scrubs the secrets in use out of every value it saves."""

import dataclasses
from typing import cast

from lamplighter.adapters.redacting.changed_by import scrubbed_by
from lamplighter.adapters.redacting.changed_calls import secret_in_changes
from lamplighter.adapters.redacting.forms import Redaction
from lamplighter.ports import (
    ActChange,
    ActStore,
    DeletedThing,
    Failure,
    Inbound,
    JobPut,
    JobRemoval,
    JsonObject,
    NewEvent,
    OperationStart,
    SavedAct,
    SideLogEvents,
    ThingChange,
)

_STORE = "act store"


class RedactingActStore:
    """Scrubs an act's result and its change, then saves them. Satisfies ActStore.

    The act store writes events and inbox rows without the log's and the
    inbox's own scrubbing stores, so it scrubs them here the same way: each
    event's payload and each message's text. It scrubs a folder's name, a
    deleted thing's title, what changed of a thing and long work's arguments
    too, which no other store holds. The outbox rows are the harness's own
    words, which the outbox does not scrub either. A yes whose changes hold a
    secret is refused, not scrubbed.
    """

    def __init__(self, inner: ActStore, redaction: Redaction) -> None:
        """Save into `inner`, with the forms of `redaction` taken out."""
        self._inner = inner
        self._redaction = redaction

    async def save(self, act: SavedAct | None, change: ActChange) -> int | Failure:
        """Save the scrubbed change and act in `inner`."""
        scrubbed = self._change(change)
        if isinstance(scrubbed, Failure):
            return scrubbed
        if act is None:
            return await self._inner.save(None, scrubbed)
        clean = self._act(act)
        if isinstance(clean, Failure):
            return clean
        return await self._inner.save(clean, scrubbed)

    async def note(self, act: SavedAct) -> int | Failure:
        """Save the scrubbed act in `inner`."""
        clean = self._act(act)
        if isinstance(clean, Failure):
            return clean
        return await self._inner.note(clean)

    async def find(self, request_id: str) -> SavedAct | None | Failure:
        """Give what `inner` gives."""
        return await self._inner.find(request_id)

    async def drop_before(self, at: str) -> int | Failure:
        """Remove the acts in `inner`."""
        return await self._inner.drop_before(at)

    def _act(self, act: SavedAct) -> SavedAct | Failure:
        # The scrub takes an object, so the result goes in one and back out.
        wrapped = self._redaction.json(_STORE, {"result": act.result})
        if isinstance(wrapped, Failure):
            return wrapped
        return dataclasses.replace(act, result=wrapped["result"])

    def _change(self, change: ActChange) -> ActChange | Failure:
        side_logs: list[SideLogEvents] = []
        for part in change.side_logs:
            events = self._events(part.events)
            if isinstance(events, Failure):
                return events
            side_logs.append(dataclasses.replace(part, events=events))
        service = change.service
        if service is not None:
            events = self._events((service.started, *service.events))
            if isinstance(events, Failure):
                return events
            service = dataclasses.replace(service, started=events[0], events=events[1:])
        accept = self._messages(change.accept)
        if isinstance(accept, Failure):
            return accept
        folders = tuple(
            dataclasses.replace(f, name=self._redaction.text(_STORE, f.name))
            for f in change.folders
        )
        changes = self._changes(change.changes)
        if isinstance(changes, Failure):
            return changes
        operations: list[OperationStart] = []
        for start in change.operations:
            params = self._redaction.json(_STORE, start.params)
            if isinstance(params, Failure):
                return params
            operations.append(dataclasses.replace(start, params=params))
        delete = change.delete
        if delete is not None:
            delete = dataclasses.replace(delete, thing=self._deleted(delete.thing))
        return dataclasses.replace(
            change,
            side_logs=tuple(side_logs),
            service=service,
            accept=accept,
            delete=delete,
            set_aside=tuple(map(self._deleted, change.set_aside)),
            folders=folders,
            changes=changes,
            put_job=self._put_job(change.put_job),
            remove_job=self._remove_job(change.remove_job),
            operations=tuple(operations),
        )

    def _messages(self, accept: tuple[Inbound, ...]) -> tuple[Inbound, ...] | Failure:
        clean: list[Inbound] = []
        for inbound in accept:
            held = secret_in_changes(self._redaction, _STORE, inbound)
            if held is not None:
                return held
            text = self._redaction.text(_STORE, inbound.text)
            clean.append(dataclasses.replace(inbound, text=text))
        return tuple(clean)

    def _deleted(self, thing: DeletedThing) -> DeletedThing:
        # What is kept beside the title is ids alone.
        title = (
            None if thing.title is None else self._redaction.text(_STORE, thing.title)
        )
        return dataclasses.replace(thing, title=title)

    def _put_job(self, put: JobPut | None) -> JobPut | None:
        # A job's own words are saved as you were shown them: a yes is bound
        # to them, so a scrub here would save another job than the one shown.
        if put is None:
            return None
        by = scrubbed_by(self._redaction, _STORE, put.by)
        return dataclasses.replace(put, by=by)

    def _remove_job(self, removal: JobRemoval | None) -> JobRemoval | None:
        if removal is None:
            return None
        by = scrubbed_by(self._redaction, _STORE, removal.by)
        return dataclasses.replace(removal, by=by)

    def _changes(
        self, changes: tuple[ThingChange, ...]
    ) -> tuple[ThingChange, ...] | Failure:
        scrubbed: list[ThingChange] = []
        for change in changes:
            # The scrub takes an object, so the two go in one and back out.
            fields = self._redaction.json(
                _STORE, {"before": change.before or {}, "after": change.after or {}}
            )
            if isinstance(fields, Failure):
                return fields
            before = None if change.before is None else fields["before"]
            after = None if change.after is None else fields["after"]
            scrubbed.append(
                dataclasses.replace(
                    change,
                    by=scrubbed_by(self._redaction, _STORE, change.by),
                    before=cast(JsonObject | None, before),
                    after=cast(JsonObject | None, after),
                )
            )
        return tuple(scrubbed)

    def _events(self, events: tuple[NewEvent, ...]) -> tuple[NewEvent, ...] | Failure:
        scrubbed: list[NewEvent] = []
        for event in events:
            payload = self._redaction.json(_STORE, event.payload)
            if isinstance(payload, Failure):
                return payload
            scrubbed.append(dataclasses.replace(event, payload=payload))
        return tuple(scrubbed)
