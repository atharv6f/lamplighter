"""Who wrote each text of a stored config: you, or a model through the loop.

A model's text reaches a config only as a candidate's one change. So a
part whose text is, word for word, the text a candidate brought in for
that part was written by that candidate's proposer. Any other text came
from your settings file or your own folder, and you wrote it.
"""

import hashlib
from collections.abc import Mapping, Sequence

from lamplighter.app.config_parts import parts_between
from lamplighter.ports import (
    CandidateRow,
    ConfigStore,
    Failure,
    RolloutRow,
    Surface,
)
from lamplighter.ports.owner_records import TextSource

type _Key = tuple[Surface, str, str]


class PartSources:
    """The writer of each text a candidate brought in, by its part and its hash."""

    def __init__(self, written: Mapping[_Key, TextSource]) -> None:
        """Hold the writers found, by surface, target and the text's hash."""
        self._written = written

    def source(self, surface: Surface, target: str, text: str) -> TextSource:
        """Give who wrote this text of this part."""
        return self._written.get((surface, target, _hash(text)), "you")


async def part_sources(
    rows: Sequence[RolloutRow], configs: ConfigStore
) -> PartSources | Failure:
    """Read the text each candidate brought in, and who proposed it."""
    written: dict[_Key, TextSource] = {}
    for row in rows:
        if not isinstance(row, CandidateRow):
            continue
        body = row.body
        record = await configs.get(body.candidate)
        if isinstance(record, Failure):
            return record
        # The proposer is a model, or the agent's own skill, which a model
        # wrote in a run; only a change you made by hand is yours.
        source: TextSource = "you" if body.proposer.kind == "you" else "model"
        for part in parts_between(None, record):
            if (part.surface, part.target) != (body.surface, body.target):
                continue
            if part.after_text is not None:
                written[(part.surface, part.target, _hash(part.after_text))] = source
    return PartSources(written)


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
