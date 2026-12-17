"""What the capability `repos` is given: the settings file, and its `[code]` held."""

from dataclasses import dataclass
from pathlib import Path

from lamplighter.app.code_settings import CODE_DEFAULTS, CodeSettings
from lamplighter.app.link.own_parts import WireSources
from lamplighter.core import Held
from lamplighter.ports import Failure

_SOURCE = "repos"


@dataclass(frozen=True)
class RepoParts:
    """The settings file's path, and the `[code]` settings the service holds.

    `held` is what a coding session reads its repositories from when it
    starts, None while the settings have no `[code]` table.
    """

    settings_file: Path
    held: Held[CodeSettings | None]

    def read(self) -> str | Failure:
        """Give the settings file's text as it is on the drive now."""
        try:
            return self.settings_file.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as error:
            return Failure(
                kind="unavailable",
                effect="none",
                message=f"{self.settings_file} could not be read: {error}.",
                source=_SOURCE,
            )

    def git(self) -> str:
        """Give the git the settings name, or the one they name by default."""
        code = self.held.get()
        return code.git if code is not None else str(CODE_DEFAULTS["git"])


def wire_repos(sources: WireSources) -> RepoParts:
    """Give the parts on the settings file the process read, holding its `[code]`.

    The reader gets them too: `repo.look` only reads, and the reader
    refuses every act.
    """
    return RepoParts(sources.settings_file, Held(sources.config.code))
