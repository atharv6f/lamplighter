"""Checks the estimate of a request's tokens against Anthropic's free count.

Run it on your Mac, from the repo's root, where the store and the key are:

    uv run python -m scripts.estimate_check --sessions 1000 --requests 200

It reads the newest sessions of the store named in the settings, and
rebuilds each step's request as the builder builds it now, from the events
before that step and today's front. The replies of a session saved
under another front, other settings or another limit go back without
their reasoning, as the builder would send them now. That covers every
session saved before requests kept the hash of those. It estimates each
and asks Anthropic's count of each, which costs nothing. It prints
numbers, and for a request the count rejects, the API's own error and the
request's shape: the role and the kinds of parts of each message, never
their text. No text of a request goes anywhere but to Anthropic's count,
the same provider every chat already sends it to, and nothing is saved.

The rule, written before the run: it passes when the estimate is at or
above the count on at least 98% of the requests (196 of 200) and never
under it by more than 2,000 tokens. Otherwise `estimate_bytes_per_token`
goes down by one, and it runs again. A request the count rejects is one
the API would reject when sent, so any such request fails the check too,
and so do fewer compared requests than were asked for, since a handful
proves nothing.
"""

import argparse
import asyncio
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters import KeychainSecrets, SystemClock
from lamplighter.adapters.redacting import Redaction
from lamplighter.app.config import Config, load_config
from lamplighter.app.main import build_models, chat_rebuild, reached, sqlite_stores
from lamplighter.app.secrets import KEY_NAME, key_refusal
from lamplighter.core import MODEL_REQUEST, NamedModel
from lamplighter.core.context_build import Built, build_request
from lamplighter.core.prompt_front import Front
from lamplighter.core.prompt_limit import prompt_limit
from lamplighter.ports import (
    Event,
    EventLog,
    Failure,
    ImagePart,
    ModelClient,
    ModelRequest,
    ReasoningPart,
    TextPart,
    ToolCallPart,
    ToolResultPart,
)

# The rule: the share of requests at or above the count, in thousandths,
# and the most any one may be under it.
LEAST_SAFE_PERMILLE = 980
MOST_UNDER_TOKENS = 2_000
# The rejected requests whose error and shape are printed.
SHOWN_REJECTED = 3
_KIND_NAMES = {
    TextPart: "text",
    ImagePart: "image",
    ToolCallPart: "tool_call",
    ToolResultPart: "tool_result",
    ReasoningPart: "reasoning",
}


@dataclass(frozen=True, slots=True)
class Pair:
    """One rebuilt request: its estimate and Anthropic's count of it."""

    estimate: int
    count: int


@dataclass(frozen=True, slots=True)
class Rejected:
    """One rebuilt request the count rejected as wrong, and what the API said."""

    shape: str
    provider_message: str
    request_id: str


@dataclass(frozen=True, slots=True)
class Verdict:
    """What the pairs show, and whether they pass the rule."""

    compared: int
    under: int
    worst_under: int
    rejected: int
    wanted: int
    passed: bool


def step_requests(
    events: Sequence[Event],
    front: Front,
    config: Config,
    model: NamedModel,
    limit: int,
) -> tuple[list[Built], int]:
    """Rebuild each step's request of one session, and count those that failed.

    A request is rebuilt from the events before it. Only the model's own
    requests are rebuilt, since another model's tokenizer counts the same
    text differently.
    """
    built: list[Built] = []
    refused = 0
    for place, event in enumerate(events):
        if event.type != MODEL_REQUEST:
            continue
        named = event.payload.get("model_name")
        if named is not None and named != model.name:
            continue
        made = build_request(events[:place], front, config.context, model, limit)
        if isinstance(made, Failure):
            refused += 1
        else:
            built.append(made)
    return built, refused


def verdict(pairs: Sequence[Pair], rejected: int, wanted: int) -> Verdict:
    """Judge the pairs, the rejected requests and the number wanted, by the rule."""
    under = [pair.count - pair.estimate for pair in pairs if pair.estimate < pair.count]
    safe = len(pairs) - len(under)
    passed = (
        len(pairs) >= max(1, wanted)
        and rejected == 0
        and safe * 1_000 >= LEAST_SAFE_PERMILLE * len(pairs)
        and max(under, default=0) <= MOST_UNDER_TOKENS
    )
    worst = max(under, default=0)
    return Verdict(len(pairs), len(under), worst, rejected, wanted, passed)


def shape(request: ModelRequest) -> str:
    """Name each message's role and the kinds of its parts, with no text."""
    return "; ".join(
        f"{place} {message.role}: "
        + " ".join(_KIND_NAMES[type(part)] for part in message.parts)
        for place, message in enumerate(request.messages)
    )


async def newest_requests(
    log: EventLog,
    front: Front,
    config: Config,
    model: NamedModel,
    sessions: int,
) -> tuple[list[Built], int] | Failure:
    """Rebuild the step requests of the newest sessions, newest session first."""
    found = await log.sessions(None)
    if isinstance(found, Failure):
        return found
    newest = sorted(found, key=lambda info: info.last_at, reverse=True)[:sessions]
    limit = prompt_limit(
        model.profile.window,
        config.run.model_max_output,
        config.context.max_prompt_tokens,
    )
    built: list[Built] = []
    refused = 0
    for info in newest:
        events = await log.read(info.session_id, 0)
        if isinstance(events, Failure):
            return events
        more, failed = step_requests(events, front, config, model, limit)
        built += more
        refused += failed
    return built, refused


async def counted(
    client: ModelClient, built: Sequence[Built], config: Config
) -> tuple[list[Pair], list[Rejected]] | Failure:
    """Ask the count of each request, one at a time.

    A request the count rejects as wrong is kept aside and the rest still
    run. Any other failure, such as a refused key, stops the check.
    """
    run = config.run
    pairs: list[Pair] = []
    rejected: list[Rejected] = []
    for one in built:
        request = one.request(
            run.model_max_output, run.model_deadline_ms, run.model_retries
        )
        count = await client.count_tokens(request)
        if isinstance(count, Failure) and count.kind == "invalid_input":
            said = count.detail
            rejected.append(
                Rejected(
                    shape(request),
                    str(said.get("provider_message")),
                    str(said.get("request_id")),
                )
            )
        elif isinstance(count, Failure):
            return count
        else:
            pairs.append(Pair(one.estimate, count))
    return pairs, rejected


async def check(config: Config, sessions: int, most: int) -> int:
    """Run the check on the store and the key of this Mac, and print what it found."""
    clock = SystemClock()
    entry = config.default_model()
    rebuild = chat_rebuild(config)
    front = Front(rebuild.tools, rebuild.system_texts)
    key = KeychainSecrets().get(KEY_NAME)
    if isinstance(key, Failure):
        print(key_refusal(key, KEY_NAME), file=sys.stderr)
        return 1
    # It only reads the log, and the scrub is the one a chat uses.
    redaction = Redaction((key,), reached)
    stores = sqlite_stores(Path(config.store.dir), config, clock, redaction)
    if isinstance(stores, Failure):
        print(f"The store cannot be opened: {stores.message}", file=sys.stderr)
        return 1
    try:
        found = await newest_requests(
            stores.log, front, config, entry.named(), sessions
        )
    finally:
        stores.close()
    if isinstance(found, Failure):
        print(f"The log cannot be read: {found.message}", file=sys.stderr)
        return 1
    built, refused = found
    models = build_models(config, key, clock)
    try:
        counts = await counted(models.clients[entry.name], built[:most], config)
    finally:
        await models.close()
    if isinstance(counts, Failure):
        said = counts.detail.get("provider_message")
        print(
            f"A count failed: {counts.kind}: {counts.message} {said}", file=sys.stderr
        )
        return 1
    pairs, rejected = counts
    judged = verdict(pairs, len(rejected), most)
    print(f"Requests rebuilt: {len(built)}, refused by the builder: {refused}")
    report(judged, pairs, rejected)
    return 0 if judged.passed else 1


def report(
    judged: Verdict, pairs: Sequence[Pair], rejected: Sequence[Rejected]
) -> None:
    """Print the verdict, the rejected requests and the spread of the ratios."""
    ratios = sorted(pair.estimate / pair.count for pair in pairs if pair.count)
    print(f"Compared: {judged.compared}, of {judged.wanted} the rule needs")
    print(f"Under the count: {judged.under}, the most under: {judged.worst_under}")
    print(f"Rejected by the count: {judged.rejected}")
    for one in rejected[:SHOWN_REJECTED]:
        print(f"Rejected: {one.provider_message} (request {one.request_id})")
        print(f"Its shape: {one.shape}")
    if ratios:
        middle = ratios[len(ratios) // 2]
        print(
            f"Estimate over count: least {ratios[0]:.3f}, middle {middle:.3f},"
            f" most {ratios[-1]:.3f}"
        )
    print("Pass" if judged.passed else "Fail")


def main() -> int:
    """Read the arguments and run the check."""
    parser = argparse.ArgumentParser(prog="estimate_check")
    parser.add_argument("--config", type=Path, default=Path("lamplighter.toml"))
    parser.add_argument("--sessions", type=int, default=20)
    parser.add_argument("--requests", type=int, default=200)
    args = parser.parse_args()
    config = load_config(args.config)
    return asyncio.run(check(config, args.sessions, args.requests))


if __name__ == "__main__":
    sys.exit(main())
