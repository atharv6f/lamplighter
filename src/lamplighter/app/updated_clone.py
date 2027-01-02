"""The first start of a clone's service on a newer commit, which uses its settings.

Runs take their settings from the config in use, which is saved in the store. So
what a new version brings in its settings file counts only once it is in use. An
installed app sees to that when its version changes, and this does it for a clone,
however the clone came to its commit.

At a start on the same commit nothing is put in use: you may be changing the file.
"""

from pathlib import Path

from lamplighter.adapters.drive import replace_flushed
from lamplighter.app.code_revision import UNKNOWN
from lamplighter.app.draft_in_use import VersionStores, settings_in_use_again
from lamplighter.app.new_version import VersionStart
from lamplighter.ports import Failure

# The file in the store that names the commit whose settings were last put in use.
SETTINGS_OF = "settings_of_commit"
_SHOWN_CHARS = 8


def clone_start(stores: VersionStores, store: Path) -> VersionStart | None:
    """Give this start as one of a new version, or None on the commit of the last.

    Nothing is known of a clone that git doesn't read, so its start is no new one.
    A clone is never on trial: `service update` goes back by itself before the
    restart when the new version does not take the settings.
    """
    # Your own changes of the code are marked after the commit, and make no version.
    commit = stores.revision.partition("+")[0]
    mark = store / SETTINGS_OF
    if commit == UNKNOWN or _read(mark) == commit:
        return None

    async def keep() -> Failure | None:
        reason = f"Version {commit[:_SHOWN_CHARS]}."
        refused = await settings_in_use_again(stores, reason)
        if refused is not None:
            return refused
        # Cut off before this, the next start finds them in use and adds no row.
        try:
            replace_flushed(mark, f"{commit}\n".encode("ascii"))
        except OSError as error:
            return Failure(
                kind="unavailable",
                effect="unknown",
                message=f"{mark} could not be written: {error.strerror}.",
                source="UpdatedClone",
            )
        return None

    return VersionStart(on_trial=False, keep=keep)


def _read(mark: Path) -> str | None:
    try:
        return mark.read_text(encoding="ascii").strip()
    except FileNotFoundError:
        return None
