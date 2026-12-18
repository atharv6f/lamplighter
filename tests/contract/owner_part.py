"""Puts the owner's own part in place of a point's parts, when a run from the app asks.

The app's run names the point and the owner's module in two settings of
the environment. The module gives `make_part(folder)`, which builds the
part on an empty folder. Only the points whose parts are each built
from a folder alone take one.
"""

import importlib.util
import os
from collections.abc import Callable
from pathlib import Path
from typing import cast

from lamplighter.app.self_test_runs import OWNER_PART, OWNER_POINT, YOURS


def parts_for[T](
    point: str, made: dict[str, Callable[[Path], T]]
) -> dict[str, Callable[[Path], T]]:
    """Give the parts a point's tests run on: the owner's alone, when a run names it."""
    if os.environ.get(OWNER_POINT) != point:
        return made
    # The module is the owner's: its part is taken to be what it says it is.
    return {YOURS: cast(Callable[[Path], T], _owner_part(Path(os.environ[OWNER_PART])))}


def _owner_part(path: Path) -> Callable[[Path], object]:
    spec = importlib.util.spec_from_file_location("owner_part", path)
    if spec is None or spec.loader is None:
        raise ValueError(f"{path} is not a Python module")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    make = getattr(module, "make_part", None)
    if not callable(make):
        raise ValueError(f"{path} gives no make_part(folder)")
    return cast(Callable[[Path], object], make)
