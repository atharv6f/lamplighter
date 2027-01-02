"""Every span name and attribute name a span can hold, in one place.

Names that start with `gen_ai.` are the OpenTelemetry GenAI conventions at
version 0.1.0. `error.type` is OpenTelemetry's general name for an error's
kind. `openinference.span.kind` is the one name of Phoenix's own scheme,
because the conventions have no step, check or screen. Names that start
with `lamp.` are this repo's. A name that changes here needs a new layout
number.
"""

from lamplighter import ports

# A person finds a trace in a list by these names, so they say what happened
# in plain words. The conventions' own words are in `gen_ai.operation.name`.
# A run is named by what started it.
RUN_SPANS = {
    "message": "chat message",
    "job": "job",
    "repair": "repair",
    "follow_up": "job's follow-up",
    "found": "what a check found",
    "sub_run": "sub-run",
    "shadow": "rehearsal",
    "comment": "comment",
    "handed": "call from the app",
}
RUN_SPAN = "run"
STEP_SPAN = "step"
MODEL_SPAN = "model"
SUMMARY_SPAN = "summary by"
TOOL_SPAN = "tool"
CHECK_SPAN = "check"
SCREEN_SPAN = "screen"

# On every span. The sink forgets a session's spans by the first.
CONVERSATION_ID = ports.SESSION_ATTRIBUTE
RUN_ID = "lamp.run_id"
CONFIG_ID = "lamp.config_id"
LAYOUT = "lamp.layout"
SEQ = "lamp.seq"
ERROR_TYPE = "error.type"

# On the run's span.
OPERATION = "gen_ai.operation.name"
AGENT_NAME = "gen_ai.agent.name"
RUN_TRIGGER = "lamp.run.trigger"
RUN_END_REASON = "lamp.run.end_reason"
RUN_END_DETAIL = "lamp.run.end_detail"
RUN_STEPS = "lamp.run.steps"
RUN_TOOL_CALLS = "lamp.run.tool_calls"
RUN_INPUT_TOKENS = "lamp.run.input_tokens"
RUN_CACHE_READ_TOKENS = "lamp.run.cache_read_tokens"
RUN_CACHE_WRITE_TOKENS = "lamp.run.cache_write_tokens"
RUN_OUTPUT_TOKENS = "lamp.run.output_tokens"
RUN_COST = "lamp.run.cost_micro_dollars"
RUN_CALLS_WITHOUT_COST = "lamp.run.calls_without_cost"
RUN_CALLS_WITHOUT_USAGE = "lamp.run.calls_without_usage"
RUN_CALLS_WITHOUT_REPLY = "lamp.run.calls_without_reply"

# On the run's span and on its check's span.
CHECK_OUTCOME = "lamp.check.outcome"
CHECK_STRENGTH = "lamp.check.strength"
CHECK_ID = "lamp.check.id"

# On a screening move's span.
SCREEN_RESULTS = "lamp.screen.results"
SCREEN_WINDOWS = "lamp.screen.windows"
SCREEN_HITS = "lamp.screen.hits"
SCREEN_UNSCREENED = "lamp.screen.unscreened"
SCREEN_DURATION_MS = "lamp.screen.duration_ms"

# On a step's, a check's and a screening move's span.
OPENINFERENCE_KIND = "openinference.span.kind"
STEP = "lamp.step"

# On a model call's span.
PROVIDER = "gen_ai.provider.name"
REQUEST_MODEL = "gen_ai.request.model"
RESPONSE_MODEL = "gen_ai.response.model"
MODEL_LABEL = ports.MODEL_LABEL_ATTRIBUTE
FINISH_REASONS = "gen_ai.response.finish_reasons"
INPUT_TOKENS = "gen_ai.usage.input_tokens"
OUTPUT_TOKENS = "gen_ai.usage.output_tokens"
CACHE_READ_TOKENS = "gen_ai.usage.cache_read.input_tokens"
CACHE_WRITE_TOKENS = "gen_ai.usage.cache_write.input_tokens"
COST = "lamp.cost_micro_dollars"
FIRST_TEXT_MS = "lamp.first_text_ms"
TOOL_CALLS = "lamp.tool_calls"
PURPOSE = "lamp.purpose"

# On a tool call's span.
TOOL_NAME = "gen_ai.tool.name"
TOOL_TYPE = "gen_ai.tool.type"
ACTION_CLASS = "lamp.action_class"
EFFECT_ID = "lamp.effect_id"
STARTS = "lamp.starts"
RESULT_CHARS = "lamp.result_chars"
FULL_OUTPUT_SHA256 = "lamp.full_output_sha256"
FULL_OUTPUT_BYTES = "lamp.full_output_bytes"
OUTSIDE_TEXT = "lamp.outside_text"
HARNESS_KIND = "lamp.harness_kind"

# The events on a step's span, or on the run's when no step follows, and
# what they hold.
CONTEXT_TRIMMED = "lamp.context.trimmed"
CONTEXT_TOO_LARGE = "lamp.context.too_large"
CONTEXT_UPTO = "lamp.context.upto"
CONTEXT_ESTIMATE = "lamp.context.estimate"
CONTEXT_LIMIT = "lamp.context.limit"

# The fixed values some of the names above take.
INVOKE_AGENT = "invoke_agent"
CHAT = "chat"
EXECUTE_TOOL = "execute_tool"
AGENT = "lamplighter"
CHAIN = "CHAIN"
EVALUATOR = "EVALUATOR"
GUARDRAIL = "GUARDRAIL"
FUNCTION = "function"
FOR_A_STEP = "step"
FOR_A_SUMMARY = "compaction"
