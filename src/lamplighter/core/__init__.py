"""The agent's own logic. Imports ports, never adapters."""

from lamplighter.core import harness_texts
from lamplighter.core.approval_step import Waiting
from lamplighter.core.arguments_check import problems, unsupported
from lamplighter.core.chat_session import Wake, drive
from lamplighter.core.config_id import config_id
from lamplighter.core.context_settings import ContextSettings
from lamplighter.core.cost import Prices, cost_micro_dollars
from lamplighter.core.day_report import DayReport
from lamplighter.core.delivery import deliver_due
from lamplighter.core.event_types import (
    CANCELLED,
    COMPACTION,
    LIMIT_HIT,
    MODEL_REQUEST,
    MODEL_RESPONSE,
    REPLY_READY,
    ROUTE_DECIDED,
    SESSION_STARTED,
    TOOL_INTENT,
    TOOL_RESULT,
)
from lamplighter.core.failure_cases import (
    CONFIG_CHARS,
    Case,
    CaseSource,
    case_id,
    case_types,
    kept_from_proposer,
    ran_outside,
    source_cases,
    trial_run,
)
from lamplighter.core.intake import run_intake, take
from lamplighter.core.loop_limits import (
    LOOP_EXPERIMENT,
    HeldOutUses,
    cost_per_valid_trial,
    held_out_counts,
    month_of,
    month_spend,
    room,
    trials_not_run,
)
from lamplighter.core.memory_day import MemoryDay
from lamplighter.core.memory_gate import (
    Candidate,
    Decision,
    gate,
    reaches_as_far,
    twins,
)
from lamplighter.core.memory_index import index_order
from lamplighter.core.memory_moves import (
    approved,
    confirmed,
    expired,
    forgotten,
    refused,
    retired,
    unfinished_moves,
)
from lamplighter.core.memory_replies import (
    forget_reason_problem,
    not_in_use_text,
    remember_text,
)
from lamplighter.core.memory_settings import MemorySettings
from lamplighter.core.memory_source import source_lines
from lamplighter.core.memory_text import normal
from lamplighter.core.memory_tools import memory_specs, with_memory
from lamplighter.core.observers import (
    ModelCallEnded,
    ModelCallStarted,
    Observers,
    ToolCallEnded,
    ToolCallStarted,
)
from lamplighter.core.packet import packet
from lamplighter.core.policy import (
    RESERVED_IDS,
    PolicySettings,
    Rule,
    Verdict,
    in_protected,
)
from lamplighter.core.probe_answer import ProbeAnswer, probe_answer
from lamplighter.core.probe_grade import (
    PROBE_KINDS,
    Probe,
    ProbeKind,
    probe_message,
    probe_passes,
)
from lamplighter.core.projector_loop import pass_to_the_end, project_while_open
from lamplighter.core.prompt_front import Front, SkillEntry, front_texts, skills_index
from lamplighter.core.prompt_limit import prompt_limit
from lamplighter.core.proposer import (
    EARLIER_SHOWN,
    MOST_CASES,
    PROPOSED_SURFACES,
    ActiveTexts,
    Described,
    Earlier,
    Proposal,
    ProposerAsk,
    Reached,
    ShownCase,
    proposer_request,
    read_proposal,
)
from lamplighter.core.question import escaped
from lamplighter.core.recovery import UnfinishedSession, UnfinishedWork, unfinished_work
from lamplighter.core.reply import Reply, fold_reply
from lamplighter.core.rollout_rule import RolloutRule, rollout_rule, rollout_rule_hash
from lamplighter.core.route_step import ask_health
from lamplighter.core.route_table import NamedModel, Route, RouteWhen
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_ending import TurnEnd
from lamplighter.core.run_spans import SPAN_LAYOUT
from lamplighter.core.run_spec import RunSettings, RunSpec
from lamplighter.core.run_summary import RunSummary, run_summary
from lamplighter.core.run_turn import run_turn
from lamplighter.core.running_sessions import RunningSessions
from lamplighter.core.saved_facts import TokenCounts, saved_cost
from lamplighter.core.secret_shapes import secret_shape
from lamplighter.core.session_front import session_front
from lamplighter.core.session_privacy import session_is_private
from lamplighter.core.token_estimate import Rate, fixed_rate, front_bytes, tokens_at
from lamplighter.core.tool_descriptions import described
from lamplighter.core.trace_projector import PassDone, TraceProjector
from lamplighter.core.transcript import rebuild_messages
from lamplighter.core.typed_answer import typed_answer
from lamplighter.core.upcasters import UPCASTERS
from lamplighter.core.usable_reply import ReplyReason, ReplyVerdict, judge_reply

__all__ = [
    "CONFIG_CHARS",
    "Case",
    "CaseSource",
    "case_id",
    "case_types",
    "kept_from_proposer",
    "LOOP_EXPERIMENT",
    "HeldOutUses",
    "held_out_counts",
    "trials_not_run",
    "cost_per_valid_trial",
    "month_of",
    "month_spend",
    "room",
    "RolloutRule",
    "rollout_rule",
    "rollout_rule_hash",
    "packet",
    "proposer_request",
    "read_proposal",
    "EARLIER_SHOWN",
    "MOST_CASES",
    "PROPOSED_SURFACES",
    "ActiveTexts",
    "Described",
    "Earlier",
    "Proposal",
    "ProposerAsk",
    "Reached",
    "ShownCase",
    "ran_outside",
    "source_cases",
    "trial_run",
    "MemoryDay",
    "index_order",
    "Candidate",
    "Decision",
    "gate",
    "reaches_as_far",
    "twins",
    "approved",
    "confirmed",
    "expired",
    "forgotten",
    "refused",
    "retired",
    "unfinished_moves",
    "forget_reason_problem",
    "not_in_use_text",
    "remember_text",
    "source_lines",
    "normal",
    "escaped",
    "typed_answer",
    "PROBE_KINDS",
    "Probe",
    "ProbeAnswer",
    "ProbeKind",
    "probe_answer",
    "probe_message",
    "probe_passes",
    "CANCELLED",
    "LIMIT_HIT",
    "MODEL_REQUEST",
    "REPLY_READY",
    "ROUTE_DECIDED",
    "UPCASTERS",
    "SESSION_STARTED",
    "SPAN_LAYOUT",
    "TOOL_INTENT",
    "COMPACTION",
    "MODEL_RESPONSE",
    "TOOL_RESULT",
    "DayReport",
    "Deps",
    "ModelCallEnded",
    "ModelCallStarted",
    "Observers",
    "PassDone",
    "Prices",
    "NamedModel",
    "Route",
    "RouteWhen",
    "Reply",
    "RunSettings",
    "RunSpec",
    "RunningSessions",
    "ToolCallEnded",
    "ToolCallStarted",
    "TraceProjector",
    "TurnEnd",
    "Waiting",
    "Wake",
    "UnfinishedSession",
    "UnfinishedWork",
    "cost_micro_dollars",
    "deliver_due",
    "drive",
    "fold_reply",
    "harness_texts",
    "pass_to_the_end",
    "run_summary",
    "RunSummary",
    "TokenCounts",
    "saved_cost",
    "ask_health",
    "project_while_open",
    "rebuild_messages",
    "session_is_private",
    "run_intake",
    "in_protected",
    "run_turn",
    "config_id",
    "take",
    "unfinished_work",
    "unsupported",
    "problems",
    "ReplyReason",
    "ReplyVerdict",
    "judge_reply",
    "ContextSettings",
    "Rate",
    "SkillEntry",
    "fixed_rate",
    "front_bytes",
    "front_texts",
    "prompt_limit",
    "skills_index",
    "tokens_at",
    "PolicySettings",
    "RESERVED_IDS",
    "Rule",
    "Verdict",
    "Front",
    "MemorySettings",
    "session_front",
    "memory_specs",
    "secret_shape",
    "with_memory",
    "described",
]
