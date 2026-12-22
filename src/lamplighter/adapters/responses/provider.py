"""The providers that offer the Responses API, and how each one differs."""

from dataclasses import dataclass, field

from lamplighter.ports import JsonValue


@dataclass(frozen=True, slots=True)
class Provider:
    """One provider of the Responses API.

    `name` is the adapter's name in a profile, on reasoning parts and on
    failures. `label` is the name a person knows it by. `counts` says it has
    an endpoint for the exact size of a prompt. `key_page` is a page that
    only a good key opens. `extra` is sent on every
    call, for what only this provider reads.
    """

    name: str
    label: str
    base_url: str
    counts: bool
    key_page: str
    extra: dict[str, JsonValue] = field(default_factory=dict[str, JsonValue])


OPENAI = Provider(
    name="openai",
    label="OpenAI",
    base_url="https://api.openai.com/v1",
    counts=True,
    key_page="models",
)
OPENROUTER = Provider(
    name="openrouter",
    label="OpenRouter",
    base_url="https://openrouter.ai/api/v1",
    counts=False,
    # Its list of models is open to anyone, so it says nothing of a key.
    key_page="key",
    # OpenRouter passes a call on to one of several companies. This keeps it
    # from any that stores what it is sent or trains on it.
    extra={"provider": {"data_collection": "deny"}},
)
