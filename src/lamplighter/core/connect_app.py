"""How a run asks you to connect an app that it needs and you haven't connected.

In a chat the run ends with it, as it does with a question, and connecting the
app starts the next one. A job has nobody watching, so its run goes on without
the app and your connecting it runs the job again. The tool changes nothing:
only you sign in to an app and say what may be done there.
"""

import json
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace

from lamplighter.core.run_view import CallRecord
from lamplighter.ports import (
    Failure,
    JsonObject,
    JsonValue,
    Plan,
    ServerQuestion,
    ToolEntry,
    ToolProvider,
    ToolResult,
    ToolSpec,
    from_plain,
)

CONNECT_APP = "connect_app"
# The apps that can be connected, each by its name in the code, with yours.
APP_TITLES: Mapping[str, str] = {
    "gmail": "Gmail",
    "calendar": "Google Calendar",
    "notion": "Notion",
    "slack": "Slack",
    "github": "GitHub",
}
_APPS: list[JsonValue] = list(APP_TITLES)

CONNECT_APP_SPEC = ToolSpec(
    name=CONNECT_APP,
    description=(
        "Ask the user to connect an app that the work needs and that you have no"
        " tools for. Use it only for these apps, and only when the answer or the"
        " change is in the user's own account there. They sign in themselves, and"
        " you get the app's tools after that. First do the part that needs no app."
    ),
    arguments_schema={
        "type": "object",
        "properties": {
            "app": {"type": "string", "enum": _APPS},
            "why": {
                "type": "string",
                "minLength": 1,
                "maxLength": 160,
                "description": (
                    "What you need it for, in one short sentence. Name a day as they"
                    " did, such as Friday, with no date."
                ),
            },
        },
        "required": ["app", "why"],
        "additionalProperties": False,
    },
)
CONNECT_ENTRY = ToolEntry(
    spec=CONNECT_APP_SPEC,
    action_class="read",
    output_cap=1_000,
    taints=False,
    outward=False,
    outside=False,
    seen_by_others=False,
)

ASKED_IN_CHAT = "Asked. Your turn ends here, and you go on once it's connected."
# What a policy reads as the thing the call touches.
_TARGET = "you"


@dataclass(frozen=True, slots=True)
class AppAsk:
    """An app a run asked you to connect, and why, in the model's own words."""

    app: str
    why: str

    @property
    def title(self) -> str:
        """What the app is called."""
        return APP_TITLES[self.app]


@dataclass(frozen=True, slots=True)
class ConnectRead:
    """What the tool is answered from, read as the call is made.

    `connected` are the apps the run has an account of. `go_without` are those
    you told the job to do without. `for_job` is set for a job's own run.
    """

    calls: tuple[CallRecord, ...]
    connected: Collection[str]
    go_without: Collection[str]
    for_job: bool


class WithConnecting:
    """A provider's tools, with `connect_app` answered here. A ToolProvider."""

    def __init__(self, tools: ToolProvider, read: ConnectRead) -> None:
        """Answer `connect_app` from `read`, and leave every other call to `tools`."""
        self._tools = tools
        self._read = read

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the provider's entries and `connect_app`'s, by name."""
        return with_connect_app(self._tools.list_tools())

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give you as what `connect_app` touches, or the provider's target."""
        return _TARGET if name == CONNECT_APP else self._tools.target(name, arguments)

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Ask for the app, or run the provider's read."""
        if name != CONNECT_APP:
            return await self._tools.call(name, arguments, confirmed)
        ask = app_ask_of(arguments)
        wrong = _why_not(ask, self._read)
        if wrong is not None:
            return ToolResult(text=wrong, is_error=True, effect="none")
        said = asked_in_job(ask.title) if self._read.for_job else ASKED_IN_CHAT
        return ToolResult(text=said, is_error=False, effect="none")

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Plan the provider's change."""
        return await self._tools.plan(name, arguments)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Apply the provider's change."""
        return await self._tools.apply(name, arguments, plan, confirmed)

    async def check(self, probe: JsonObject) -> bool | None:
        """Check the provider's probe."""
        return await self._tools.check(probe)


def with_connect_app(entries: Sequence[ToolEntry]) -> tuple[ToolEntry, ...]:
    """Give the entries with `connect_app`'s, by name.

    Raises ValueError when another tool has its name.
    """
    if any(entry.spec.name == CONNECT_APP for entry in entries):
        raise ValueError(f"a tool is named {CONNECT_APP}, which a run uses: rename it")
    return tuple(sorted((*entries, CONNECT_ENTRY), key=lambda entry: entry.spec.name))


def app_ask_of(arguments: JsonObject) -> AppAsk:
    """Give the app a call of `connect_app` names, and why, as one line."""
    said = from_plain(AppAsk, arguments)
    return replace(said, why=" ".join(said.why.split()))


def app_asked_in(calls: Sequence[CallRecord], reply_seq: int) -> AppAsk | None:
    """Give the app that reply asked you to connect, or None when it asked for none."""
    for call in calls:
        name, _, arguments = call.key
        if call.reply_seq != reply_seq or name != CONNECT_APP:
            continue
        if call.result is not None and not call.is_error:
            return app_ask_of(json.loads(arguments))
    return None


def app_ask_text(title: str, why: str) -> str:
    """Give the ask as text, for a place that shows no card."""
    return f"{title} isn't connected. {why}\nConnect it in Lamplighter on your Mac."


def connected_text(title: str) -> str:
    """Tell the model of a chat that the app it asked for is connected.

    The account isn't named: its name may be its service's own words.
    """
    return f"{title} is connected now. Go on with what I asked."


def says_connected(text: str, answers: str | None) -> bool:
    """Say whether a message is the service's own word that an app is connected.

    You can type the same words, but only the service sends them as an answer.
    """
    return answers is not None and text in map(connected_text, APP_TITLES.values())


def asked_in_job(title: str) -> str:
    """Tell a job's run that the app was asked for, and to do the rest."""
    return (
        f"The user is asked to connect {title}, and the job runs again once they do."
        f" Do the rest of the work now without {title}, and say in your reply what"
        " is missing."
    )


def already_connected(title: str) -> str:
    """Turn back an ask for an app the run can use already."""
    return (
        f"Not asked. {title} is connected, and you have its tools. If the user wants"
        " to add another account of it, send the same call again."
    )


def go_on_without(title: str) -> str:
    """Turn back an ask for an app you told the job to do without."""
    return (
        f"Not asked. The user said this job goes on without {title}. Do the rest of"
        " the work, and say in your reply what is missing."
    )


def _why_not(ask: AppAsk, read: ConnectRead) -> str | None:
    if ask.app in read.go_without:
        return go_on_without(ask.title)
    if ask.app not in read.connected:
        return None
    told = already_connected(ask.title)
    # A job has the accounts you gave it, and asks for no second one.
    again = any(
        call.key[0] == CONNECT_APP and call.result == told for call in read.calls
    )
    return None if again and not read.for_job else told
