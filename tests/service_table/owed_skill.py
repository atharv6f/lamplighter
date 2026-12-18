"""Your draft, and a promotion that still owes your folder its skill, before a start.

A candidate config with one more skill was put in use, and the process
was killed before it wrote the skill into your folder. So the config in
use holds the skill and your folder does not: the service writes it the
first time it reads your draft, so the skill never reads as a hand edit.
"""

import asyncio
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters.in_memory import InMemoryConfigStore, InMemoryRolloutLedger
from lamplighter.app.config_record import Draft, read_draft, refused_config
from lamplighter.ports import JsonObject, RolloutRow
from tests.config_kit import SKILL, with_skill
from tests.rollout_kit import candidate, override
from tests.settings_text import GOOD

SKILL_NAME = "read-first"


@dataclass(frozen=True)
class SkillOwed:
    """The settings file, the stored configs and the rollout's rows, as left.

    `seeded` is how many rows the rollout held before the first start.
    """

    settings: Path
    configs: InMemoryConfigStore
    rollout: InMemoryRolloutLedger
    seeded: int


def skill_owed(folder: Path, own_dir: str) -> SkillOwed:
    """Write the made-up settings in `folder`, your folder at `own_dir`, the rows."""
    settings = folder / "settings" / "settings.toml"
    settings.parent.mkdir(parents=True)
    settings.write_text(
        GOOD.replace('own_dir = "~/made-up-own"', f'own_dir = "{own_dir}"')
    )
    draft = read_draft(settings)
    assert isinstance(draft, Draft), draft
    configs = InMemoryConfigStore(refused_config)
    first = _stored(configs, draft.record)
    promoted = _stored(configs, with_skill(draft.record, SKILL_NAME, SKILL))
    rows: tuple[RolloutRow, ...] = (
        override(first, None),
        candidate(promoted, first, target=SKILL_NAME),
        # Put in use by your override that names the candidate, which owes
        # your folder the candidate's skill.
        override(promoted, first, promoted),
    )
    rollout = InMemoryRolloutLedger()
    for row in rows:
        assert asyncio.run(rollout.append(row)) is None
    return SkillOwed(settings, configs, rollout, len(rows))


def _stored(configs: InMemoryConfigStore, record: JsonObject) -> str:
    stored = asyncio.run(configs.put(record))
    assert isinstance(stored, str), stored
    return stored
