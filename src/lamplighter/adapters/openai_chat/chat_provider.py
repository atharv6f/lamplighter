"""The providers called in the chat completions format, and how they differ."""

from dataclasses import dataclass, field

from lamplighter.ports import JsonObject, JsonValue


@dataclass(frozen=True, slots=True)
class ChatProvider:
    """One provider of the chat completions format, and what only it asks for.

    `name` is the adapter's name in a profile, on reasoning parts and on
    failures. `label` is the name a person knows it by. The other three are
    fields a request carries:

    - `unsigned_turn` on a turn with tool calls whose thinking this provider
      did not write, as another model's turn;
    - `unsigned_call` on the first call of such a turn;
    - `quiet` when the reply should come with as little thinking as can be.
    """

    name: str
    label: str
    unsigned_turn: JsonObject = field(default_factory=dict[str, JsonValue])
    unsigned_call: JsonObject = field(default_factory=dict[str, JsonValue])
    quiet: JsonObject = field(default_factory=dict[str, JsonValue])


GOOGLE = ChatProvider(
    name="google",
    label="Google",
    # Gemini 3 signs its calls and refuses a turn whose first call has no
    # signature. This one is what Google gives for a call it did not make:
    # https://ai.google.dev/gemini-api/docs/generate-content/thought-signatures
    unsigned_call={
        "extra_content": {
            "google": {"thought_signature": "skip_thought_signature_validator"}
        }
    },
    # Its thinking models cannot be told not to think at all.
    quiet={"reasoning_effort": "low"},
)
GOOGLE_ADDRESS = "https://generativelanguage.googleapis.com/v1beta/openai"

# DeepSeek refuses a history with tool calls and no thinking beside them:
# https://api-docs.deepseek.com/guides/thinking_mode/
_UNSIGNED_TURNS: dict[str, JsonObject] = {"deepseek": {"reasoning_content": ""}}


def chat_provider(name: str, label: str) -> ChatProvider:
    """Give a provider that you added by its name in the list or by its address."""
    return ChatProvider(name, label, unsigned_turn=_UNSIGNED_TURNS.get(name, {}))
