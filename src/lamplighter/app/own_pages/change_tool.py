"""The `change_lamplighter` tool: one change on one of Lamplighter's own pages.

It makes the change through the act the page itself sends. What the act takes on
its page it takes here: nothing more than asking, a press, or your touch.
"""

from collections.abc import Callable, Mapping
from typing import cast

from lamplighter.app.link.act_runner import ActLook
from lamplighter.app.link.chat_acts import ChatActs
from lamplighter.app.own_pages import accounts, chats, deleted, needs_you
from lamplighter.app.own_pages import settings_page as settings
from lamplighter.app.own_pages.look_tool import NOT_NOW
from lamplighter.app.own_pages.page import Asking, Builder, Change, why_not
from lamplighter.app.own_pages.work_settings import SET_CHAT_MODEL, set_chat_model
from lamplighter.core.link import OWN_CHANGE
from lamplighter.ports import (
    Failure,
    JsonObject,
    PageLink,
    PageStep,
    PageYes,
    Plan,
    ToolEntry,
    ToolResult,
    ToolSpec,
    WayBack,
    from_stored,
    no_way_back_recipe,
    put_back_recipe,
    to_plain,
)
from lamplighter.ports.owner_link import Refusal

CHANGE_LAMPLIGHTER = "change_lamplighter"
OPENS = (
    "The person sees a button that opens the page {page}. Nothing was changed. Say in"
    " one short sentence that they do this there."
)
ASKS_TO_DELETE = (
    "The person sees a button that deletes the chat after asking them. Nothing was"
    " deleted. Say in one short sentence that they press it."
)
NO_PAGE = "There is no page {what}. These are there: {names}."
IS_SO = "It is so already, so nothing was changed: {line}"
# A second question for it would only stand beside the first, and a change made at
# once would answer the first for you.
ASKED_ALREADY = (
    "This very change waits for the person's yes already, in another chat. Nothing"
    " was changed. Only they can answer, and they see a button that opens that chat."
    " Say so in one short sentence, and don't ask for the change again."
)
DONE = "Done, and the person sees it under your reply: {line}"
CHANGED_MEANWHILE = "This changed meanwhile, so nothing was done. Look at it again."
_OUTPUT_CAP = 2_000
_PROBE = "own_change"
# From the least yes to the most.
_YESES: tuple[PageYes, ...] = ("none", "press", "strong")
_BUTTONS: Mapping[str, str] = {
    "general": "General",
    "models": "Models",
    "permissions": "Permissions",
    "privacy": "Privacy",
    "notifications": "Notifications",
    "usage": "Usage",
    "phone": "iPhone",
    "connections": "Connections",
    "deleted": "Deleted",
    "needs_you": "Needs you",
    "sent_and_changed": "Sent and changed",
}
_BUILDERS: Mapping[str, Builder] = {
    "set": settings.change,
    "put_off": needs_you.put_off,
    "allow_less": accounts.allow_less,
    "bring_back": deleted.bring_back,
    "rename_chat": chats.rename,
    "move_chat": chats.move,
}
# What only an undo does, so the tool never offers it.
_PUTS_BACK: Mapping[str, Builder] = {
    "show_again": needs_you.show_again,
    "answer_as_before": accounts.answer_as_before,
    SET_CHAT_MODEL: set_chat_model,
}
_SCHEMA: JsonObject = {
    "type": "object",
    "properties": {
        "do": {
            "type": "string",
            "enum": [*_BUILDERS, "delete_chat", "open_page"],
            "description": "set: change one setting. put_off: show something that"
            " waits for the person again later, and hide it in Needs you until then."
            " allow_less: have an account or one of its tools ask"
            " first, or never be used. bring_back: take one thing out of Deleted."
            " open_page: a button to the page where the person does what only they"
            " can do.",
        },
        "what": {
            "type": "string",
            "description": "The setting's name, or the id look_at_lamplighter gives."
            " For a chat: this, or its id. For open_page: general, models"
            " (their keys too), permissions (Touch ID too), privacy (other saved"
            " keys), notifications, usage, phone, connections, deleted, needs_you,"
            " sent_and_changed.",
        },
        "to": {
            "type": "string",
            "description": "The new value, name or folder. For put_off: YYYY-MM-DD"
            " HH:MM, or a day alone. For allow_less: ask or never. Leave it out to"
            " take a name or a folder away.",
        },
    },
    "required": ["do", "what"],
    "additionalProperties": False,
}
_SPEC = ToolSpec(
    CHANGE_LAMPLIGHTER,
    "Change Lamplighter itself when the person's newest message asks for it: one"
    " setting, account, chat or thing that waits. When they say how you should act"
    " from now on, that is a setting: what to ask first or never do, when to notify"
    " them, how long your work may run, or the time zone they are in. Call this for"
    " it, because a promise or something remembered changes nothing. For what"
    " only the person can do, such as answering a question that waits, keys, signing"
    " in again, pairing a phone, or turning off the fingerprint check, which is"
    " Touch ID, use open_page."
    " Never repeat a key they typed. A question, a wish they don't act on, or"
    " something said about someone else is no ask: answer it and change nothing. Look"
    " at the page first. If a model could mean this chat or every chat, change this"
    " chat. Say that something is changed only when the result says so.",
    _SCHEMA,
)


# What is so after each change but a setting's, as you would read it.
_DONE_LINES: Mapping[str, str] = {
    "put_off": "One thing that waits for you is hidden in Needs you until {to}, and"
    " shown again then.",
    "allow_less ask": "Lamplighter asks you each time before it uses {what},"
    " which is one of your accounts or a tool of one.",
    "allow_less never": "Lamplighter never uses {what}, which is one of your"
    " accounts or a tool of one.",
    "bring_back": "{what} is taken out of Deleted, and back where it was.",
    "rename_chat": "The chat is called {to}.",
    "move_chat": "The chat is in the folder {to}.",
    "delete_chat": "A button asks you whether to delete the chat. Nothing else is so.",
    "open_page": "A button opens the page {what} for you. Nothing else is so.",
}


def _meanings() -> dict[str, str]:
    """Say what is so after each change, for a second reading."""
    of_settings = {
        f"set {name} {value}".strip(): line
        for name, setting in settings.SETTINGS.items()
        for value, line in setting.lines.items()
    }
    return {**of_settings, **_DONE_LINES}


class ChangeTool:
    """Makes a change on one of Lamplighter's own pages. Satisfies ToolProvider.

    `acts` gives the pages' own acts, or None while they can't be reached yet.
    """

    def __init__(self, acts: Callable[[], ChatActs | None], knows_kept: bool) -> None:
        """Change through `acts` what a run that may know kept things, or not, sees."""
        self._acts = acts
        self._knows_kept = knows_kept
        # The changes whose `apply` has not ended, which `check` can't answer for.
        self._applying: set[str] = set()

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the tool's entry: a change that stays on this Mac."""
        return (
            ToolEntry(
                _SPEC,
                "compensable",
                _OUTPUT_CAP,
                taints=False,
                outward=False,
                outside=False,
                seen_by_others=False,
                own_pages=True,
                meanings=_meanings(),
            ),
        )

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give what is changed: a setting's name or a thing's id."""
        del name
        return str(arguments.get("what"))

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Refuse: the tool is a change, which is planned and applied."""
        del arguments, confirmed
        return _refused(f"{name} is not a read.")

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Work the change out, and how much of a yes its page takes for it."""
        acts = self._acts()
        if acts is None:
            return NOT_NOW
        asking = Asking(acts, str(arguments.get("from_chat")), self._knows_kept)
        step = PageStep(
            str(arguments.get("do")),
            str(arguments.get("what")),
            cast(str | None, arguments.get("to")),
        )
        if step.do == "open_page":
            return _page_button(step.what)
        if step.do == "delete_chat":
            return await _delete_button(asking, step.what)
        found = await looked_at(asking, step)
        if isinstance(found, ToolResult | Failure):
            return found
        change, takes = found
        waits = await needs_you.asked_already(asking, change.shown)
        if isinstance(waits, Failure):
            return waits
        if waits is not None:
            return ToolResult(
                ASKED_ALREADY, is_error=False, effect="none", pages=(waits,)
            )
        return Plan(
            target=self.target(name, arguments),
            probe=_probe(change, takes),
            undo=_undo(change),
            whole={OWN_CHANGE: to_plain(change.shown), "takes": takes},
            page_yes=takes,
            asks_after_outside=change.asks_after_outside,
            said=change.shown.line,
        )

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Make the change on the yes it was planned with, or say why not."""
        del name, confirmed
        acts = self._acts()
        if acts is None:
            return NOT_NOW
        step, made, given = _probed(plan.probe or {})
        asking = Asking(acts, str(arguments.get("from_chat")), self._knows_kept)
        self._applying.add(made)
        try:
            return await carried_out(asking, step, made, given)
        finally:
            self._applying.discard(made)

    async def check(self, probe: JsonObject) -> bool | None:
        """Say whether what the change made is so, or None for another probe."""
        acts = self._acts()
        if probe.get("kind") != _PROBE or acts is None:
            return None
        step, made, _ = _probed(probe)
        if made in self._applying:
            return None
        # No chat asks here: a step names each chat by its id.
        asking = Asking(acts, "", knows_kept=True)
        if step.do == "bring_back":
            back = await deleted.is_back(asking, step.what)
            return None if isinstance(back, Failure) else back
        found = await built(asking, step)
        return found.now == made if isinstance(found, Change) else None


async def built(asking: Asking, step: PageStep) -> Change | str | Refusal | Failure:
    """Work out the change a step makes now."""
    builder = {**_BUILDERS, **_PUTS_BACK}[step.do]
    return await builder(asking, step.what, step.to)


async def looked_at(
    asking: Asking, step: PageStep
) -> tuple[Change, PageYes] | ToolResult | Failure:
    """Give the change and the yes it takes, or why there is none to make."""
    change = await built(asking, step)
    if isinstance(change, Failure):
        return change
    if not isinstance(change, Change):
        return _refused(why_not(change))
    if change.now == change.made:
        text = IS_SO.format(line=change.shown.line)
        return ToolResult(text, is_error=False, effect="none")
    look = await asking.acts.look(change.call, change.params)
    if isinstance(look, Failure):
        return look
    if not isinstance(look, ActLook):
        return _refused(why_not(look))
    takes: PageYes = look.level
    if _YESES.index(change.takes) > _YESES.index(takes):
        takes = change.takes
    return change, takes


async def carried_out(
    asking: Asking, step: PageStep, made: str, given: PageYes
) -> ToolResult | Failure:
    """Make the step's change, if it still makes just this and takes no more."""
    found = await looked_at(asking, step)
    if isinstance(found, ToolResult | Failure):
        return found
    change, takes = found
    if change.made != made or _YESES.index(takes) > _YESES.index(given):
        return _refused(CHANGED_MEANWHILE)
    done = await asking.acts.do(change.call, change.params, given)
    if isinstance(done, Failure):
        return done
    if isinstance(done, Refusal):
        # An act whose last step failed was done all the same, and says so.
        effect = "none" if done.effect == "none" else "done"
        return ToolResult(why_not(done), is_error=True, effect=effect)
    text = DONE.format(line=change.shown.line)
    return ToolResult(text, is_error=False, effect="done")


def _probe(change: Change, takes: PageYes) -> JsonObject:
    return {
        "kind": _PROBE,
        "v": 1,
        "step": to_plain(change.step),
        "made": change.made,
        "takes": takes,
    }


def _probed(probe: JsonObject) -> tuple[PageStep, str, PageYes]:
    step = from_stored(PageStep, probe["step"])
    return step, str(probe["made"]), cast(PageYes, probe["takes"])


def _undo(change: Change) -> JsonObject:
    if change.back is None:
        return no_way_back_recipe(change.shown)
    return put_back_recipe(WayBack(change.shown, change.back, change.made))


def _page_button(what: str) -> ToolResult:
    title = _BUTTONS.get(what)
    if title is None:
        return _refused(NO_PAGE.format(what=what, names=", ".join(_BUTTONS)))
    return ToolResult(
        OPENS.format(page=title),
        is_error=False,
        effect="none",
        pages=(PageLink(what, title),),
    )


async def _delete_button(asking: Asking, what: str) -> ToolResult | Failure:
    button = await chats.delete_button(asking, what)
    if isinstance(button, Failure):
        return button
    if isinstance(button, str):
        return _refused(button)
    return ToolResult(ASKS_TO_DELETE, is_error=False, effect="none", pages=(button,))


def _refused(text: str) -> ToolResult:
    return ToolResult(text, is_error=True, effect="none")
