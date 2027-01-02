"""`loop propose`: one proposer call, and the candidate or the refusal it leaves.

The proposer is shown only what `proposer_request` builds: the packets of
the type's newest usable cases, the active config's texts, and a word for
each earlier try. Its change is then held to the change rules, and stored
as a candidate made from the active config. Once the call has given
its reply, its cost is kept in a row, as a candidate's or as a refused
proposal's, whenever the ledger can be written. A call cut short, by a
kill or Ctrl-C, keeps none: the counts come only with a reply's end.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.adapters.builtin_tools import builtin_entries
from lamplighter.app.active_config import NO_CONFIG
from lamplighter.app.bench_cases import FoundCase
from lamplighter.app.candidate_reached import candidate_reached
from lamplighter.app.config import Config
from lamplighter.app.config_change import (
    Change,
    ChangedSurface,
    apply_change,
    current_text,
    refused_target,
)
from lamplighter.app.config_files import config_files, files_diff
from lamplighter.app.config_record import config_from_record
from lamplighter.app.hidden_text import hidden_character, hidden_in
from lamplighter.app.loop_parts import Known, LoopParts, read_known
from lamplighter.app.run_offers import any_sees
from lamplighter.core import (
    EARLIER_SHOWN,
    MOST_CASES,
    ActiveTexts,
    Described,
    Earlier,
    Proposal,
    ProposerAsk,
    Reached,
    Reply,
    ShownCase,
    cost_micro_dollars,
    described,
    fold_reply,
    kept_from_proposer,
    packet,
    proposer_request,
    read_proposal,
    with_memory,
)
from lamplighter.ports import (
    MOST_REASON,
    CandidateBody,
    CandidateRow,
    ConfigStore,
    Failure,
    JsonObject,
    ProposalRefusedBody,
    ProposalRefusedRow,
    Proposer,
    RolloutRow,
    config_record_id,
    refused_rollout_row,
    rollout_state,
    to_plain,
    utc_text,
)


@dataclass(frozen=True, slots=True)
class _Active:
    """The active config: its id, its stored record, and the config it runs as."""

    config_id: str
    record: JsonObject
    config: Config


@dataclass(frozen=True, slots=True)
class _Asked:
    """A request that may be sent, with what the command knows about it."""

    ask: ProposerAsk
    failure_type: str
    cases: tuple[FoundCase, ...]
    tools: frozenset[str]
    refusal_id: str


async def propose(
    parts: LoopParts, failure_type: str, surface: ChangedSurface, target: str
) -> int:
    """Ask the proposer for one change to the target, and keep what it gives.

    Nothing is written when the request may not be made: no config in
    use, a target no change may reach, too few usable cases, a refused
    row the ledger would not take, or no key.
    """
    ready = await _ready(parts, failure_type, surface, target)
    if isinstance(ready, str):
        return parts.refuse(ready)
    known, active, asked = ready
    answer = await _call(parts, active.config, asked.ask)
    if isinstance(answer, str):
        return parts.refuse(answer)
    reply, proposer = answer
    proposal = _checked(read_proposal(asked.ask, reply))
    if isinstance(proposal, Failure):
        return await _refusal(parts, asked, proposer, proposal.message, None)
    return await _keep(parts, known.rows, active, asked, proposal, proposer)


async def show_request(
    parts: LoopParts, failure_type: str, surface: ChangedSurface, target: str
) -> int:
    """Print the request `loop propose` would send, and send nothing.

    It is the request value propose builds, from the same cases and
    earlier tries, so you can read all the proposer would be shown before
    a paid call. It is printed before the model adapter's own last checks
    and wire form. It is refused where propose refuses before the call,
    but it reads no key and checks no model. It adds no row; like every
    `loop` command, it first does the folder writes earlier rows still owe.
    """
    ready = await _ready(parts, failure_type, surface, target)
    if isinstance(ready, str):
        return parts.refuse(ready)
    request = ready[2].ask.request
    # Kept as typed, as the packet printer does, so case text in another
    # script reads as it is.
    print(json.dumps(to_plain(request), indent=2, ensure_ascii=False), file=parts.out)
    return 0


async def _ready(
    parts: LoopParts, failure_type: str, surface: ChangedSurface, target: str
) -> tuple[Known, _Active, _Asked] | str:
    # Everything up to the call, or why the call may not be made.
    known = await read_known(parts)
    if isinstance(known, str):
        return known
    active = await _active(parts, known.rows)
    if isinstance(active, str):
        return active
    asked = await _asked(parts, known, active, failure_type, surface, target)
    if isinstance(asked, str):
        return asked
    return known, active, asked


async def _active(parts: LoopParts, rows: Sequence[RolloutRow]) -> _Active | str:
    # Read from the same rows as the rest, so the candidate's parent is the
    # config its texts were taken from.
    active = rollout_state(rows).active
    if active is None:
        return NO_CONFIG
    record = await parts.configs.get(active)
    if isinstance(record, Failure):
        return record.message
    return _Active(active, record, config_from_record(record, parts.place))


async def _asked(
    parts: LoopParts,
    known: Known,
    active: _Active,
    failure_type: str,
    surface: ChangedSurface,
    target: str,
) -> _Asked | str:
    tools = _listed_tools(active.config)
    names = frozenset(tool.name for tool in tools)
    refused = refused_target(active.record, surface, target, names)
    if refused is not None:
        return refused.message
    chosen = _usable(known, failure_type, surface)[:MOST_CASES]
    earlier = await _earlier(parts, known, active.config, failure_type)
    if isinstance(earlier, Failure):
        return earlier.message
    texts = ActiveTexts(
        current_text=current_text(active.record, surface, target),
        skills=tuple(
            Described(skill.name, skill.description)
            for skill in active.config.own.index()
        ),
        tools=tools,
    )
    shown = [
        ShownCase(
            found.case,
            packet(found.case, found.events, found.check_output, found.rules),
        )
        for found in chosen
    ]
    ask = proposer_request(
        failure_type, surface, target, shown, texts, earlier, known.held_out_run_sets
    )
    if isinstance(ask, Failure):
        return ask.message
    asked = _Asked(ask, failure_type, tuple(chosen), names, parts.ids.new_id())
    # The refused row is the one row a paid call always writes, so a request
    # whose refused row the ledger would not take is never sent: a skill's
    # name, for one, may be longer than a target the ledger keeps.
    model = Proposer("model", active.config.default_model().name, 0, 0, 0)
    draft = _refused_row(parts, asked, model, "")
    unkept = refused_rollout_row(known.rows, draft)
    return asked if unkept is None else unkept.message


def _listed_tools(config: Config) -> tuple[Described, ...]:
    # The tools a run of the config lists, each with the description it sends.
    entries = with_memory(
        builtin_entries(config.tools, config.own.loadable(), any_sees(config.models)),
        config.memory,
    )
    return tuple(
        Described(entry.spec.name, entry.spec.description)
        for entry in described(entries, dict(config.own.tool_descriptions))
    )


def _usable(
    known: Known, failure_type: str, surface: ChangedSurface
) -> list[FoundCase]:
    # Newest first, as the cases are read. A tool's description is in every
    # run, so a case that read outside text is left out of a change to one.
    return [
        found
        for found in known.cases
        if found.case.failure_type == failure_type
        and kept_from_proposer(found.case) is None
        and not (surface == "tool_description" and found.case.from_outside)
    ]


async def _earlier(
    parts: LoopParts, known: Known, config: Config, failure_type: str
) -> list[Earlier] | Failure:
    # A case the proposer may see now. One not among the cases at all, such
    # as one from a held-out run set, is not.
    open_cases = {
        found.case.case
        for found in known.cases
        if kept_from_proposer(found.case) is None
    }
    made = [
        row
        for row in reversed(known.rows)
        if isinstance(row, CandidateRow | ProposalRefusedRow)
        and row.body.failure_type == failure_type
    ]
    earlier: list[Earlier] = []
    for row in made[:EARLIER_SHOWN]:
        kept = not set(row.body.cases) <= open_cases or _stays_here(row.body, config)
        if isinstance(row, ProposalRefusedRow):
            earlier.append(_refused_earlier(row.body, kept))
            continue
        reached = await candidate_reached(parts, known.rows, known.ledger, row.body)
        if isinstance(reached, Failure):
            return reached
        one = await _candidate_earlier(parts.configs, row.body, kept, reached)
        if isinstance(one, Failure):
            return one
        earlier.append(one)
    return earlier


def _stays_here(body: CandidateBody | ProposalRefusedBody, config: Config) -> bool:
    # What a model on this Mac proposed stays on it, once the proposer is a model
    # elsewhere. A model the settings no longer name may have been either.
    if body.proposer.model is None or config.default_model().profile.stays_on_mac:
        return False
    here = {each.name: each.profile.stays_on_mac for each in config.models}
    return here.get(body.proposer.model, True)


def _refused_earlier(body: ProposalRefusedBody, kept: bool) -> Earlier:
    # A refused proposal is shown by its surface, the target you typed and
    # its fate, never by text the model wrote, so whether its cases read
    # outside text changes nothing that is shown.
    return Earlier(
        surface=body.surface,
        target=body.target,
        proposer=body.proposer.kind,
        from_outside=False,
        from_kept_case=kept,
        reason=None,
        diff=None,
        reached="refused",
    )


async def _candidate_earlier(
    configs: ConfigStore, body: CandidateBody, kept: bool, reached: Reached
) -> Earlier | Failure:
    diff = await _stored_diff(configs, body.parent, body.candidate)
    if isinstance(diff, Failure):
        return diff
    return Earlier(
        surface=body.surface,
        target=body.target,
        proposer=body.proposer.kind,
        from_outside=body.from_outside,
        from_kept_case=kept,
        reason=body.reason,
        diff=diff,
        reached=reached,
    )


async def _stored_diff(configs: ConfigStore, parent: str, child: str) -> str | Failure:
    old = await configs.get(parent)
    if isinstance(old, Failure):
        return old
    new = await configs.get(child)
    if isinstance(new, Failure):
        return new
    return _diff(old, new)


def _diff(parent: JsonObject, child: JsonObject) -> str:
    return files_diff("parent", config_files(parent), "candidate", config_files(child))


async def _call(
    parts: LoopParts, config: Config, ask: ProposerAsk
) -> tuple[Reply, Proposer] | str:
    # The model a chat run that is not kept here starts on.
    entry = config.default_model()
    models = parts.models(config)
    if isinstance(models, Failure):
        return models.message
    try:
        health = models.health.get(entry.name)
        down = None if health is None else await health.health()
        if down is not None:
            return f"The model {entry.name} is not up: {down.message}"
        stream = models.clients[entry.name].stream(ask.request)
        events = [event async for event in stream]
    finally:
        await models.close()
    reply = fold_reply(events)
    usage = reply.usage
    if usage is None:
        return reply, Proposer("model", entry.name, 0, 0, 0)
    prices = entry.named().prices
    cost = None if prices is None else cost_micro_dollars(usage, prices)
    if prices is not None and cost is None:
        print(
            "The reply left out a token count, so its cost is kept as 0.",
            file=parts.errors,
        )
    counts = (usage.input_uncached, usage.cache_read, usage.cache_write)
    return reply, Proposer(
        kind="model",
        model=entry.name,
        input_tokens=sum(count or 0 for count in counts),
        output_tokens=usage.output or 0,
        micro_dollars=cost or 0,
    )


def _checked(proposal: Proposal | Failure) -> Proposal | Failure:
    # The reason and the note are printed and stored, so a character that
    # moves a terminal's cursor or hides text is refused, as in a config.
    if isinstance(proposal, Failure):
        return proposal
    hidden = hidden_in(
        {"reason": proposal.reason, "check_note": proposal.check_note}, "the proposal"
    )
    if hidden is None:
        return proposal
    return Failure(
        kind="invalid_input",
        effect="none",
        message=f"The proposal's {hidden}.",
        source="loop",
    )


async def _keep(
    parts: LoopParts,
    rows: Sequence[RolloutRow],
    active: _Active,
    asked: _Asked,
    proposal: Proposal,
    proposer: Proposer,
) -> int:
    note = proposal.check_note
    change = Change(
        proposal.surface, proposal.target, proposal.replaces_sha256, proposal.new_text
    )
    child = apply_change(active.record, change, asked.tools)
    if isinstance(child, Failure):
        return await _refusal(parts, asked, proposer, child.message, note)
    child_id = config_record_id(child)
    if any(
        isinstance(row, CandidateRow) and row.body.candidate == child_id for row in rows
    ):
        why = f"The change makes candidate {child_id[:12]}, which was proposed before."
        return await _refusal(parts, asked, proposer, why, note)
    stored = await parts.configs.put(child)
    if isinstance(stored, Failure):
        return await _refusal(parts, asked, proposer, stored.message, note)
    failed = await parts.rollout.append(
        _candidate_row(parts, active, asked, proposal, proposer, child_id)
    )
    if failed is not None:
        return await _refusal(parts, asked, proposer, failed.message, note)
    _print_candidate(parts, child_id, _diff(active.record, child), proposal, proposer)
    return 0


def _candidate_row(
    parts: LoopParts,
    active: _Active,
    asked: _Asked,
    proposal: Proposal,
    proposer: Proposer,
    child_id: str,
) -> CandidateRow:
    return CandidateRow(
        kind="candidate",
        row_id=parts.ids.new_id(),
        at=utc_text(parts.clock.now()),
        by="command",
        code_revision=parts.revision,
        body=CandidateBody(
            candidate=child_id,
            parent=active.config_id,
            surface=proposal.surface,
            target=proposal.target,
            replaces_sha256=proposal.replaces_sha256,
            failure_type=asked.failure_type,
            cases=tuple(found.case.case for found in asked.cases),
            proposer=proposer,
            reason=proposal.reason,
            from_outside=any(found.case.from_outside for found in asked.cases),
            unmeasured=False,
            check_note=proposal.check_note,
        ),
    )


async def _refusal(
    parts: LoopParts, asked: _Asked, proposer: Proposer, why: str, note: str | None
) -> int:
    # Said first, so the reason is printed even when its row cannot be kept.
    print(_shown(why), file=parts.errors)
    if note is not None:
        print(f"A note on a check: {note}", file=parts.errors)
    failed = await parts.rollout.append(_refused_row(parts, asked, proposer, why))
    if failed is not None:
        return parts.refuse(f"The call's cost could not be kept: {failed.message}")
    return 1


def _refused_row(
    parts: LoopParts, asked: _Asked, proposer: Proposer, why: str
) -> ProposalRefusedRow:
    return ProposalRefusedRow(
        kind="proposal_refused",
        row_id=asked.refusal_id,
        at=utc_text(parts.clock.now()),
        by="command",
        code_revision=parts.revision,
        body=ProposalRefusedBody(
            failure_type=asked.failure_type,
            surface=asked.ask.surface,
            target=asked.ask.target,
            cases=tuple(found.case.case for found in asked.cases),
            proposer=proposer,
            why=why[:MOST_REASON],
        ),
    )


def _print_candidate(
    parts: LoopParts, child_id: str, diff: str, proposal: Proposal, proposer: Proposer
) -> None:
    dollars = proposer.micro_dollars / 1_000_000
    print(f"Candidate {child_id[:12]} is stored. Its change:", file=parts.out)
    print(diff, end="", file=parts.out)
    print(f"Why: {proposal.reason}", file=parts.out)
    if proposal.check_note is not None:
        print(f"A note on a check: {proposal.check_note}", file=parts.out)
    print(
        f"The call read {proposer.input_tokens} tokens, wrote"
        f" {proposer.output_tokens}, and cost ${dollars:.4f}.",
        file=parts.out,
    )


def _shown(text: str) -> str:
    # A refusal may quote the model's words, and a terminal acts on some
    # characters, so each hidden one is printed as its code instead.
    return "".join(
        f"\\u{ord(character):04x}" if hidden_character(character) else character
        for character in text
    )
