"""What the capability `improvement` is given: where to read the loop from, per call."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.loop_parts import LoopParts
from lamplighter.ports import (
    Clock,
    ConfigStore,
    ExperimentLedger,
    Failure,
    IdSource,
    RolloutLedger,
)


@dataclass(frozen=True)
class LoopRead:
    """Where one read of the loop reads from, as the `loop` commands read it.

    `rollout` is the rollout's ledger, `configs` the stored configs,
    `ledger` the bench's book of experiments, or None while the bench's
    folder is not there, as before its first run, `rule_file` the rollout
    rule in the checkout, and `settings_file` the settings file whose
    `[loop]` table says what the loop may use. `clock` gives the month the
    limits count in.
    """

    rollout: RolloutLedger
    configs: ConfigStore
    ledger: ExperimentLedger | None
    rule_file: Path
    settings_file: Path
    clock: Clock


@dataclass(frozen=True)
class OwnFolder:
    """Where a move of the config in use writes your own folder, as `loop` does.

    `own_dir` is your folder, and `done_file` names the last row whose
    writes are done.
    """

    own_dir: Path
    done_file: Path


# Builds what `loop try` runs on, writing each line it says to the stream,
# and looking at the function for whether you asked it to stop; or says
# why it cannot, such as a bench settings file that does not read.
type TryBuild = Callable[[TextIO, Callable[[], bool]], LoopParts | Failure]


@dataclass(frozen=True)
class LoopBuilt:
    """What `app/main.py` builds for the improvement calls.

    `read()` gives where to read the loop from, or says why it cannot,
    such as a bench settings file that does not read. The bench's
    settings are read again at each call, as each `loop` command reads
    them at its start, so a change of them is taken up with no restart.
    The books it gives are the same ones from call to call, so each
    keeps the rows it has parsed. `folder` is
    where a move writes your folder, and `ids` names each row a move
    appends and the temporary files its writes go through. `trying`
    builds what a try runs on, at its start, as `lamplighter loop try`
    builds it.
    """

    read: Callable[[], LoopRead | Failure]
    folder: OwnFolder
    ids: IdSource
    trying: TryBuild


@dataclass(frozen=True)
class ImprovementParts:
    """The improvement calls' parts: where to read the loop from, built at each call.

    `folder` is where a move of the config in use writes your folder,
    `ids` names each row and temporary file, `trying` builds what a try
    runs on, and `revision` is the code the process runs, saved on each
    row it writes.
    """

    read: Callable[[], LoopRead | Failure]
    folder: OwnFolder
    ids: IdSource
    trying: TryBuild
    revision: str


def wire_improvement(sources: WireSources) -> ImprovementParts | None:
    """Give the parts wherever `app/main.py` built them, the reader included.

    The reader serves the reads alone: it refuses every act before a
    handler is looked up.
    """
    built = sources.built.find(LoopBuilt)
    if built is None:
        return None
    return ImprovementParts(
        built.read, built.folder, built.ids, built.trying, sources.code_revision
    )
