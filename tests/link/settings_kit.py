"""Your settings as a test's link holds them: in memory, with each write kept."""

from dataclasses import dataclass, field

from lamplighter.app.link.settings_parts import SettingsParts
from lamplighter.app.owner import Owner
from lamplighter.core import Held
from lamplighter.ports import Failure

TRACE_SETTING = "http://127.0.0.1:6006"


@dataclass
class KeptSettings:
    """The owner files written, the viewer's state, and how often it started again."""

    written: list[Owner] = field(default_factory=list[Owner])
    refuse: Failure | None = None
    up: bool = True
    restarts: int = 0

    def write(self, owner: Owner) -> Failure | None:
        """Keep the file's settings, or refuse as the test asked."""
        if self.refuse is not None:
            return self.refuse
        self.written.append(owner)
        return None

    async def viewer_up(self) -> bool:
        """Say whether the viewer answers, as the test set it."""
        return self.up

    async def restart_viewer(self) -> None:
        """Count a start of the viewer."""
        self.restarts += 1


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
    )
