"""What a comparison writes for a model in place of the notes a person writes for `run`.

`models bakeoff run` takes a notes file: the four hard requirements with
their evidence, where the weights came from, their quant, the memory the
footprint does not show, and whether the server takes an adapter per
request. A comparison has no one to write it, so each field comes from
something it can show:

- `loopback_only` and `pinned` pass by how the server is run: the
  settings refuse an address off 127.0.0.1, and the start script binds
  127.0.0.1 and refuses weights whose hash is not the entry's.
- `broken_call_visible` and `prompt_over_window_caught` are the server's
  behaviour, not the weights', so they and the adapter fields are carried
  from the latest candidate row of the same server and version. With
  none, each requirement is not passed: a server no one showed to be safe
  is never chosen.
- The added bytes are the model's own weights that its server's
  footprint leaves out, given by the caller. They are never carried: a
  row of another model holds other weights.
- `weights_source` is the entry's `weights_from`, and `quant` is empty:
  nothing the comparison reads names it reliably.
"""

from collections.abc import Sequence

from lamplighter.app.bakeoff_measure import CandidateNotes
from lamplighter.app.model_settings import LocalServer, ModelEntry
from lamplighter.bench import HARD, CandidateMeasures
from lamplighter.ports import BakeoffBody, BakeoffRow, LedgerRow, Verdict, from_plain

_NEVER_SHOWN = "Never shown for {server}: no bake-off row of this server is there."


def notes_for(
    rows: Sequence[LedgerRow], entry: ModelEntry, unshown_bytes: int
) -> CandidateNotes:
    """Give the notes of a model on this Mac, from its entry and the book's rows.

    `unshown_bytes` is the memory of its weights that its server's footprint
    does not show.
    """
    local = entry.local
    assert local is not None, "only a model on this Mac is compared"
    shown = _latest_of_server(rows, local)
    hard = tuple(_verdict(name, local, shown) for name in HARD)
    measures = None if shown is None else _measures(shown)
    if shown is None or measures is None:
        return CandidateNotes(
            weights_source=_source(local),
            quant="",
            added_bytes=unshown_bytes,
            adapter_per_request="no",
            adapter_evidence=_NEVER_SHOWN.format(server=local.server),
            hard=hard,
        )
    return CandidateNotes(
        weights_source=_source(local),
        quant="",
        added_bytes=unshown_bytes,
        adapter_per_request=measures.adapter_per_request,
        adapter_evidence=_carried(measures.adapter_evidence, shown),
        hard=hard,
    )


def _verdict(name: str, local: LocalServer, shown: BakeoffBody | None) -> Verdict:
    if name == "loopback_only":
        return Verdict(
            name,
            True,
            f"The settings refuse an address off 127.0.0.1, {local.base_url} is"
            " on it, and scripts/local_model.sh binds --host 127.0.0.1.",
        )
    if name == "pinned":
        return Verdict(
            name,
            True,
            "scripts/local_model.sh refuses weights whose hash is not"
            f" {local.weights_sha256}.",
        )
    found = None if shown is None else _named(shown, name)
    if shown is None or found is None:
        return Verdict(name, False, _NEVER_SHOWN.format(server=local.server))
    return Verdict(name, found.passed, _carried(found.evidence, shown))


def _latest_of_server(
    rows: Sequence[LedgerRow], local: LocalServer
) -> BakeoffBody | None:
    found = [
        r.body
        for r in rows
        if isinstance(r, BakeoffRow)
        and r.body.stage == "candidate"
        and (r.body.server, r.body.server_version) == (local.kind, local.server)
    ]
    return found[-1] if found else None


def _named(body: BakeoffBody, name: str) -> Verdict | None:
    return next((v for v in body.hard if v.name == name), None)


def _measures(body: BakeoffBody) -> CandidateMeasures | None:
    try:
        return from_plain(CandidateMeasures, body.criteria)
    except ValueError:
        return None


def _carried(evidence: str, shown: BakeoffBody) -> str:
    return f"Carried from the row of {shown.server} {shown.model}: {evidence}"


def _source(local: LocalServer) -> str:
    weights = local.weights
    if weights is None:
        return "Not named in the settings."
    return f"https://huggingface.co/{weights.repo} at {weights.revision}"
