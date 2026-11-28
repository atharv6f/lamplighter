"""Works out the paths no change may touch, and checks the checkout among them.

None of them comes from a setting the agent can reach: the settings
file's folder is where the file was read, the checkout is where this code
is, and the store is where its state is.
"""

import os
import tomllib
from pathlib import Path
from typing import cast

ENV_NOTICE = (
    "A .env file is in the checkout. Once the key is in the Keychain, delete it."
)


def checked_checkout(checkout: Path) -> Path:
    """Give the checkout, resolved, once it is shown to hold this project.

    Raises ValueError when its `pyproject.toml` is missing or names another
    project: the package was then installed as a copy, and the folder two
    above it is inside a virtual environment, which protects nothing.
    """
    resolved = checkout.resolve()
    pyproject = resolved / "pyproject.toml"
    try:
        with pyproject.open("rb") as file:
            project: object = tomllib.load(file).get("project")
    except (OSError, tomllib.TOMLDecodeError):
        project = None
    name = (
        cast(dict[str, object], project).get("name")
        if isinstance(project, dict)
        else None
    )
    if name != "lamplighter":
        raise ValueError(
            f"{resolved} holds no pyproject.toml of lamplighter, so this code is not"
            " run from its checkout and the checkout cannot be protected"
        )
    return resolved


def env_notice(checkout: Path) -> str | None:
    """Give the notice to show when a `.env` is in the checkout, or None.

    The file is found by its name alone. It is never opened.
    """
    return ENV_NOTICE if os.path.lexists(checkout / ".env") else None
