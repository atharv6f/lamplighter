"""The level rows of the reruns: a press, with a challenge when a model is paid.

Asking again, or running again in rehearsal, takes no power: it changes
nothing in the world. On a model on this Mac it costs nothing, so the
request is the press. A paid model spends money, so a press challenge
comes first and its lines give the cost, which is seen before it is spent.
"""

from collections.abc import Mapping

from lamplighter.core.link.confirm_level import Difference, LevelRow
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_records import ConfirmLevel

# The model the call is sent to, or the models a re-run may ask, as a
# difference names it.
MODEL = "model"
# The fact the handler read: whether that model, or any of them, is paid.
PAID = "paid"


def model_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class asking a model: a press challenge when paid, done at once on this Mac."""
    del difference
    # Read strictly: anything but a plain False is paid.
    return "none" if facts.get(PAID) is False else "press"


RERUN_LEVELS: Mapping[str, LevelRow] = {
    "rerun.ask_again": {MODEL: model_level},
    "rerun.from_step": {MODEL: model_level},
}
