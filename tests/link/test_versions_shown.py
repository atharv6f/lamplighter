"""What the settings page shows of your versions: the draft and the one in use."""

import asyncio
from collections.abc import Sequence
from pathlib import Path
from typing import cast

from lamplighter.adapters.in_memory import InMemoryRolloutLedger
from lamplighter.app.config_record import draft_now
from lamplighter.app.link.versions_shown import versions_shown
from lamplighter.ports import Failure, RolloutRow
from lamplighter.ports.json_value import JsonObject
from tests.rollout_kit import FIRST, override
from tests.test_trace_commands import settings

MADE_UP = Failure(kind="unavailable", effect="none", message="made up", source="t")


class BrokenLedger(InMemoryRolloutLedger):
    """A ledger whose rows cannot be read."""

    async def rows(self) -> Sequence[RolloutRow] | Failure:
        return MADE_UP


def _shown(path: Path, rollout: InMemoryRolloutLedger) -> JsonObject:
    found = asyncio.run(versions_shown(path, rollout, draft_now))
    assert isinstance(found, dict), found
    return found


def test_the_draft_s_rules_and_words_are_shown_with_no_version_in_use(
    tmp_path: Path,
) -> None:
    path = Path(settings(tmp_path))
    (tmp_path / "own").mkdir()
    (tmp_path / "own" / "AGENTS.md").write_text("Answer in short sentences.\n")
    found = _shown(path, InMemoryRolloutLedger())
    draft = cast(JsonObject, found["draft"])
    assert found["in_use"] is None
    assert draft["instructions"] == "Answer in short sentences.\n"
    policy = cast(JsonObject, draft["policy"])
    assert policy["approval_minutes"] == 4320


def test_the_version_put_in_use_is_shown(tmp_path: Path) -> None:
    rollout = InMemoryRolloutLedger()
    assert asyncio.run(rollout.append(override(FIRST, None))) is None
    assert _shown(Path(settings(tmp_path)), rollout)["in_use"] == FIRST


def test_a_change_of_the_draft_s_rules_is_shown(tmp_path: Path) -> None:
    path = Path(settings(tmp_path))
    before = _shown(path, InMemoryRolloutLedger())
    text = path.read_text()
    assert "approval_minutes = 4320" in text
    path.write_text(text.replace("approval_minutes = 4320", "approval_minutes = 45"))
    assert _shown(path, InMemoryRolloutLedger()) != before


def test_a_draft_that_does_not_load_is_shown_as_why(tmp_path: Path) -> None:
    path = tmp_path / "lamplighter.toml"
    path.write_text("this is not toml [")
    draft = cast(JsonObject, _shown(path, InMemoryRolloutLedger())["draft"])
    assert isinstance(draft["problem"], str) and draft["problem"]


def test_a_settings_file_taken_away_is_shown_as_a_draft_that_does_not_load(
    tmp_path: Path,
) -> None:
    gone = tmp_path / "lamplighter.toml"
    draft = cast(JsonObject, _shown(gone, InMemoryRolloutLedger())["draft"])
    assert draft == {
        "problem": "The settings file does not read: No such file or directory."
    }


def test_a_ledger_that_does_not_read_is_a_failure(tmp_path: Path) -> None:
    path = Path(settings(tmp_path))
    assert asyncio.run(versions_shown(path, BrokenLedger(), draft_now)) == MADE_UP
