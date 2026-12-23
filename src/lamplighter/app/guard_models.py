"""The other models a candidate is guarded on, and a config's copy sent to one of them.

Every bench trial is built not private, so it takes the config's
`always` route and runs that route's first model, and the next only when
a run moves up. The config may send other runs to other models, such as
private runs to the model on this Mac, which reads the same skills and
instructions. A change can be harmless on one model and harmful on
another, so `loop try` asks the guard once more on each of the others,
with both sides routed to that model alone.
"""

from collections.abc import Sequence
from typing import cast

from lamplighter.app.model_settings import adapter_stays_on_mac
from lamplighter.ports import JsonObject


def guard_models(baseline: JsonObject, candidate: JsonObject) -> tuple[str, ...]:
    """Give the models to guard the candidate on besides the gate's own, by name.

    They are the models that a route of each record names, less the first
    model of either record's `always` route, which the gate's own
    experiments run. A model only one side names is left out: the other
    side has no table for it, so no pair could run on it.
    """
    started_on = {_started_on(baseline), _started_on(candidate)}
    both = _named(baseline) & _named(candidate)
    return tuple(sorted(both - started_on))


def routed_copy(record: JsonObject, model: str) -> JsonObject:
    """Give the record with every run sent to `model` alone.

    Its routes become one `always` route, with the id of the record's own,
    that names only `model`. Only that model's table is kept, so the
    copy holds nothing the run cannot ask, and the cap on a call's
    output is lowered to that model's most where it is higher. Everything
    else, the skills and instructions among it, stays as it is.
    """
    settings = cast(JsonObject, record["settings"])
    table = _table(record, model)
    run = cast(JsonObject, settings["run"])
    cap = min(cast(int, run["model_max_output"]), cast(int, table["max_output"]))
    route: JsonObject = {
        "id": _routes(record)[-1]["id"],
        "when": "always",
        "models": [model],
    }
    routed: JsonObject = {
        **settings,
        "models": [table],
        "routes": [route],
        "run": {**run, "model_max_output": cap},
    }
    return {**record, "settings": routed}


def is_paid(record: JsonObject, model: str) -> bool:
    """Say whether runs on the record's `model` cost money.

    They do for any model off this Mac, also one whose prices nobody gave.
    """
    return not adapter_stays_on_mac(cast(str, _table(record, model)["adapter"]))


def _routes(record: JsonObject) -> Sequence[JsonObject]:
    # A stored record was checked when it was put: its last route is the
    # `always` one, and each route names at least one model.
    settings = cast(JsonObject, record["settings"])
    return cast(Sequence[JsonObject], settings["routes"])


def _started_on(record: JsonObject) -> str:
    ladder = cast(Sequence[str], _routes(record)[-1]["models"])
    return ladder[0]


def _named(record: JsonObject) -> set[str]:
    return {
        cast(str, name)
        for route in _routes(record)
        for name in cast(Sequence[object], route["models"])
    }


def _table(record: JsonObject, model: str) -> JsonObject:
    settings = cast(JsonObject, record["settings"])
    tables = cast(Sequence[JsonObject], settings["models"])
    return next(table for table in tables if table["name"] == model)
