"""What the capability `repos` is given: the settings file, and its `[code]` held."""

from dataclasses import dataclass
from pathlib import Path

from lamplighter.app.code_settings import CODE_DEFAULTS, CodeSettings
from lamplighter.app.coding_parts import held_code
from lamplighter.app.link.own_parts import WireSources
from lamplighter.core import Held
from lamplighter.ports import Failure

_SOURCE = "repos"


@dataclass(frozen=True)
class RepoParts:
    """The settings file's path, and the `[code]` settings coding sessions read.

    `held` is what coding sessions read their repositories from at each
    use, so a change put there is taken up with no restart. It is None
    where nothing could take a change up: in a service that started with
    coding sessions off, and in the reader, which refuses every act.
    """

    settings_file: Path
    held: Held[CodeSettings] | None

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
        if self.held is None:
            return str(CODE_DEFAULTS["git"])
        return self.held.get().git


def wire_repos(sources: WireSources) -> RepoParts:
    """Give the parts on the settings file the process read, and coding's `[code]`.

    The reader gets them too, with nothing held: `repo.look` only reads.
    """
    service = sources.service
    held = None if service is None else held_code(service.parts.coding)
    return RepoParts(sources.settings_file, held)
