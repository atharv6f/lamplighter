"""Your settings as a test's link holds them: in memory, with each write kept."""

import asyncio
from dataclasses import dataclass, field

from lamplighter.app.config_record import DraftReader
from lamplighter.app.link.settings_parts import SettingsParts
from lamplighter.app.owner import Owner
from lamplighter.core import Held
from lamplighter.ports import Failure
from lamplighter.ports.json_value import JsonValue

TRACE_SETTING = "http://127.0.0.1:6006"


@dataclass
class KeptSettings:
    """The owner files written, the viewer's state, and how often it started again."""

    written: list[Owner] = field(default_factory=list[Owner])
    refuse: Failure | None = None
    up: bool = True
    restarts: int = 0
    # How many times what follows a setting was told of a change.
    told: int = 0
    # What the settings page shows of your versions, and a failure to give
    # in its place when a test asks for one.
    versions: JsonValue = None
    versions_fail: Failure | None = None
    # A lock to look at each time the viewer is started or asked.
    lock: asyncio.Lock | None = None
    locked_when_asked: list[bool] = field(default_factory=list[bool])

    def write(self, owner: Owner) -> Failure | None:
        """Keep the file's settings, or refuse as the test asked."""
        if self.refuse is not None:
            return self.refuse
        self.written.append(owner)
        return None

    def changed(self) -> None:
        """Count a change told, which must be saved by then."""
        assert self.written
        self.told += 1

    async def viewer_up(self) -> bool:
        """Say whether the viewer answers, as the test set it."""
        self._look()
        return self.up

    async def versions_now(self, read: DraftReader) -> JsonValue | Failure:
        """Give your versions as the test set them, or the failure it asked for."""
        del read
        if self.versions_fail is not None:
            return self.versions_fail
        return self.versions

    async def restart_viewer(self) -> None:
        """Count a start of the viewer."""
        self._look()
        self.restarts += 1

    def _look(self) -> None:
        if self.lock is not None:
            self.locked_when_asked.append(self.lock.locked())


def settings_parts(
    kept: KeptSettings | None = None,
    owner: Owner | None = None,
    trace_setting: str = TRACE_SETTING,
    shares_viewer: bool = False,
) -> SettingsParts:
    """Give the settings parts on `owner`, writing to `kept`."""
    kept = KeptSettings() if kept is None else kept
    return SettingsParts(
        held=Held(Owner() if owner is None else owner),
        write=kept.write,
        trace_setting=trace_setting,
        viewer_up=kept.viewer_up,
        restart_viewer=None if shares_viewer else kept.restart_viewer,
        versions=kept.versions_now,
        changed=kept.changed,
    )
