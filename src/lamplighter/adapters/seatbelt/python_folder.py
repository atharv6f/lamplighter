"""Finds the folder a walled program must be able to read to run Python at all."""

import os
import sys


def python_folder() -> str:
    """Give the smallest folder that holds this Python's program and its library.

    Most Pythons keep both in one folder. In the Mac app the program is in
    `Helpers` and the library in `Resources`, with the compiled parts in
    `Frameworks`, so there it is the app's folder that holds all three.
    """
    library = os.path.realpath(sys.base_prefix)
    program = os.path.realpath(sys.executable)
    return os.path.commonpath([library, program])
