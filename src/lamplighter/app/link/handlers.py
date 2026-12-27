"""The table of the link's handlers, one line for each capability's module.

Which capabilities are built, and which of those are listed, is worked out
from this table and the contract's own rows, never kept by hand.
"""

from collections.abc import Mapping

from lamplighter.app.link import (
    app_models,
    artifact_change,
    artifact_files,
    artifacts,
    attention,
    audit,
    candidate_moves,
    candidate_try,
    candidates,
    chat_model,
    chat_privacy,
    checks,
    coding,
    compare_act,
    configs,
    connector_acts,
    connector_attention,
    connectors,
    delivery,
    developer,
    document_typing,
    experiments,
    files,
    folders,
    images,
    improvement,
    job_acts,
    job_day,
    job_draft,
    job_edit,
    job_pause,
    job_rehearse,
    job_runs,
    job_use,
    jobs,
    link,
    manage_sessions,
    memory,
    memory_test,
    model_comparisons,
    model_hub,
    model_providers,
    model_tests,
    models,
    modes,
    notices,
    operations,
    phone,
    privacy,
    privacy_left,
    protections,
    reply_place,
    rerun_from_step,
    reruns,
    rules,
    run_attention,
    run_record,
    safe_mode_messages,
    search,
    secrets,
    self_tests,
    sessions,
    settings,
    sheets,
    signed_confirmation,
    sites,
    skill_adding,
    skills,
    undo,
    usage,
)
from lamplighter.app.link.act_runner import ActRow
from lamplighter.app.link.context import AttentionSource, MarkOf, ReadHandler
from lamplighter.core.link import built, listed
from lamplighter.ports.owner_records import CAPABILITIES, CollectionName

READS: Mapping[str, ReadHandler] = {
    **artifacts.READS,
    **artifact_files.READS,
    **attention.READS,
    **audit.READS,
    **checks.READS,
    **candidates.READS,
    **coding.READS,
    **configs.READS,
    **connectors.READS,
    **developer.READS,
    **experiments.READS,
    **protections.READS,
    **reruns.READS,
    **self_tests.READS,
    **files.READS,
    **folders.READS,
    **images.READS,
    **improvement.READS,
    **job_day.READS,
    **job_runs.READS,
    **job_use.READS,
    **jobs.READS,
    **link.READS,
    **memory.READS,
    **memory_test.READS,
    **model_comparisons.READS,
    **models.READS,
    **app_models.READS,
    **model_providers.READS,
    **model_hub.READS,
    **model_tests.READS,
    **notices.READS,
    **operations.READS,
    **phone.READS,
    **privacy.READS,
    **privacy_left.READS,
    **rules.READS,
    **run_record.READS,
    **search.READS,
    **secrets.READS,
    **sessions.READS,
    **settings.READS,
    **sheets.READS,
    **signed_confirmation.READS,
    **sites.READS,
    **skills.READS,
    **skill_adding.READS,
    **undo.READS,
    **usage.READS,
}

ACTS: Mapping[str, ActRow] = {
    **artifact_change.ACTS,
    **document_typing.ACTS,
    **attention.ACTS,
    **audit.ACTS,
    **chat_model.ACTS,
    **chat_privacy.ACTS,
    **checks.ACTS,
    **candidate_moves.ACTS,
    **candidate_try.ACTS,
    **coding.ACTS,
    **compare_act.ACTS,
    **configs.ACTS,
    **connector_acts.ACTS,
    **delivery.ACTS,
    **folders.ACTS,
    **improvement.ACTS,
    **job_acts.ACTS,
    **job_draft.ACTS,
    **job_edit.ACTS,
    **job_pause.ACTS,
    **job_rehearse.ACTS,
    **manage_sessions.ACTS,
    **memory.ACTS,
    **memory_test.ACTS,
    **models.ACTS,
    **app_models.ACTS,
    **model_providers.ACTS,
    **model_hub.ACTS,
    **model_tests.ACTS,
    **modes.ACTS,
    **operations.ACTS,
    **phone.ACTS,
    **privacy.ACTS,
    **protections.ACTS,
    **reruns.ACTS,
    **rerun_from_step.ACTS,
    **self_tests.ACTS,
    **reply_place.ACTS,
    **rules.ACTS,
    **safe_mode_messages.ACTS,
    **secrets.ACTS,
    **sessions.ACTS,
    **settings.ACTS,
    **signed_confirmation.ACTS,
    **sites.ACTS,
    **skills.ACTS,
    **skill_adding.ACTS,
    **undo.ACTS,
    **usage.ACTS,
}

MARKS: Mapping[CollectionName, MarkOf] = {
    **attention.MARKS,
    **coding.MARKS,
    **connectors.MARKS,
    **experiments.MARKS,
    **folders.MARKS,
    **improvement.MARKS,
    **job_runs.MARKS,
    **jobs.MARKS,
    **memory.MARKS,
    **model_hub.MARKS,
    **model_tests.MARKS,
    **models.MARKS,
    **operations.MARKS,
    **phone.MARKS,
    **secrets.MARKS,
    **settings.MARKS,
    **sites.MARKS,
    **skills.MARKS,
}

# The source of each kind of attention entry built so far.
ATTENTION: tuple[AttentionSource, ...] = (
    attention.open_questions,
    memory.held_facts,
    safe_mode_messages.kept_messages,
    *candidates.ATTENTION,
    *connector_attention.ATTENTION,
    run_attention.runs_to_look_at,
)

# The link service answers `link.hello` itself, and each connection opens
# and closes its own watch, so these count as handled.
_ANSWERED = frozenset({"link.hello", "watch.open", "watch.close", *READS, *ACTS})


def built_capabilities() -> tuple[str, ...]:
    """Give the capabilities whose every call has a handler, in the contract's order."""
    calls_of = {row.name: row.calls for row in CAPABILITIES.values()}
    found = built(calls_of, _ANSWERED)
    return tuple(name for name in CAPABILITIES if name in found)


def listed_capabilities() -> tuple[str, ...]:
    """Give the built capabilities whose needs are all listed.

    This is the list `link.hello` gives, and the one the capability gate holds calls to.
    """
    needs_of = {row.name: row.after for row in CAPABILITIES.values()}
    return listed(needs_of, built_capabilities())
