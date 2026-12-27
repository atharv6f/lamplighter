"""What the capability `settings` is given: your settings as held, and their effects.

The service holds your settings and puts a new value after a change is
saved, so each part that reads them takes the change up at its next use.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from lamplighter.app.config_record import DraftReader
from lamplighter.app.owner import Owner
from lamplighter.core import Held
from lamplighter.ports import Failure
from lamplighter.ports.json_value import JsonValue


@dataclass(frozen=True)
class SettingsParts:
    """Your settings now, how a change is kept, and the trace viewer they name.

    `held` gives your settings now. `write` saves the owner file whole,
    forced to the drive, or gives the drive's failure. `trace_setting` is
    the trace store's address in the settings file, which your trace port
    moves. `viewer_up` says whether the trace viewer answers now.
    `restart_viewer` starts the viewer again on the port in force, or is
    None for an instance that shares another's viewer. `versions` gives
    what the settings page shows of your versions, the draft's rules and
    instructions and the id of the one in use, which the settings' mark
    hashes too, or a store's failure. It reads the draft with the reader
    it is given. `changed` has what follows a setting take the new ones up
    at once.
    """

    held: Held[Owner]
    write: Callable[[Owner], Failure | None]
    trace_setting: str
    viewer_up: Callable[[], Awaitable[bool]]
    restart_viewer: Callable[[], Awaitable[None]] | None
    versions: Callable[[DraftReader], Awaitable[JsonValue | Failure]]
    changed: Callable[[], None]
