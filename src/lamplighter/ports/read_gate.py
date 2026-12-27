"""Who asks to read a saved thing, and whether they may know of a private one."""

from typing import Literal

# `you` is the app or the terminal. A `private_run` is a run of a private
# chat or job, and a `run` any other.
type Asker = Literal["you", "private_run", "run"]


def run_asker(private: bool) -> Asker:
    """Give the asker a run is, from whether its session is private.

    Which model it uses doesn't count. An ordinary chat may use the one on
    this Mac, and its next message may go to a model elsewhere with all this
    one read.
    """
    return "private_run" if private else "run"


def may_know(asker: Asker, private: bool) -> bool:
    """Say whether the asker may know of a thing that is `private`, or isn't.

    It is the one rule of privacy between saved things: only a run that isn't
    private is kept from a private thing, and to that run it must look as if
    there were no such thing.
    """
    return asker != "run" or not private
