"""Keeps how hard the apps on this Mac say their models can be told to think.

A model of Ollama or LM Studio has its levels written in the settings when it is
added. One added before there were levels has none there, and only its app knows
them. So the service asks the app, and keeps the answer while it runs. It is not
saved: the entry stays as it is, and there is nothing for you to put in use.
"""

import dataclasses
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field

from lamplighter.app.model_settings import ModelEntry
from lamplighter.app.thinking_levels import entry_levels, with_efforts
from lamplighter.core import RunSpec
from lamplighter.ports import EffortRange, ServerKind

# The list of levels says nothing of a model of these.
_ONLY_THE_APP_KNOWS: frozenset[ServerKind] = frozenset({"ollama", "lm_studio"})


@dataclass
class LevelsSaid:
    """What each app said last, by what a request calls its model."""

    _said: dict[ServerKind, Mapping[str, EffortRange]] = field(
        default_factory=dict[ServerKind, Mapping[str, EffortRange]]
    )

    def hear(self, kind: ServerKind, levels: Mapping[str, EffortRange]) -> None:
        """Keep what an app that answered says of all its models.

        A busy app may leave out how hard one can think, which is no reason to
        forget what it said before.
        """
        before = self._said.get(kind, {})
        self._said[kind] = {
            name: said if said.efforts else before.get(name, said)
            for name, said in levels.items()
        }

    def levels(self, entry: ModelEntry) -> EffortRange:
        """Give how hard an entry's model can be told to think, as far as is known."""
        known = entry_levels(entry)
        if known.efforts or entry.yours is None:
            return known
        said = self._said.get(entry.yours.kind, {})
        return said.get(entry.profile.model, known)

    def lacks(self, entries: Iterable[ModelEntry]) -> bool:
        """Say whether an app that never answered could tell more of an entry."""
        return any(
            entry.yours is not None
            and entry.yours.kind in _ONLY_THE_APP_KNOWS - self._said.keys()
            and not entry_levels(entry).efforts
            for entry in entries
        )

    def put_in(self, spec: RunSpec, entries: Collection[ModelEntry]) -> RunSpec:
        """Give the spec with the levels known now, which are in no config id."""
        now = {entry.name: self.levels(entry) for entry in entries}
        models = tuple(
            dataclasses.replace(
                named, profile=with_efforts(named.profile, now[named.name])
            )
            if named.name in now
            else named
            for named in spec.models
        )
        return dataclasses.replace(spec, models=models)
