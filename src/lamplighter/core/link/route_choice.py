"""Which of the three choices your routes amount to, for the work that is not private.

Private work always stays on this Mac, so only the routes that hold for
every other run are read: those whose `when` is not `kept_here`. The three
choices, from the one that keeps the most on this Mac:

- `this_mac_only`: each such route lists only models on this Mac;
- `this_mac_first`: each lists models on this Mac first, then paid ones;
- `paid_only`: each lists only models off this Mac.

Routes written by hand into anything else are none of the three.
"""

from collections.abc import Sequence

from lamplighter.ports.owner_records import RouteChoice


def route_choice(
    ladders: Sequence[Sequence[str]], on_this_mac: frozenset[str]
) -> RouteChoice | None:
    """Give the choice the ladders of the routes that are not private amount to.

    `ladders` are those routes' lists of models, main model first, and
    `on_this_mac` the names of the models that run on this Mac. None when
    the ladders are none of the three, or disagree, or there are none.
    """
    found: set[RouteChoice | None] = {
        _ladder_choice(ladder, on_this_mac) for ladder in ladders
    }
    if len(found) != 1:
        return None
    (choice,) = found
    return choice


def _ladder_choice(
    ladder: Sequence[str], on_this_mac: frozenset[str]
) -> RouteChoice | None:
    here = [name in on_this_mac for name in ladder]
    if not here:
        return None
    if all(here):
        return "this_mac_only"
    if not any(here):
        return "paid_only"
    # Models on this Mac first, then only paid ones: once a run moves off
    # this Mac it never comes back.
    first_paid = here.index(False)
    if all(here[:first_paid]) and not any(here[first_paid:]):
        return "this_mac_first"
    return None


def sends_more_off_this_mac(
    before: Sequence[str], after: Sequence[str], on_this_mac: frozenset[str]
) -> bool:
    """Say whether moving from one ladder to the other sends more work off this Mac.

    A ladder all on this Mac sends the least, one that starts on it sends
    less than one that starts off it, and what follows a start off this
    Mac adds nothing.
    """
    return _sent_off(after, on_this_mac) > _sent_off(before, on_this_mac)


def _sent_off(ladder: Sequence[str], on_this_mac: frozenset[str]) -> int:
    if all(name in on_this_mac for name in ladder):
        return 0
    return 1 if ladder[0] in on_this_mac else 2
