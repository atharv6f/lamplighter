"""`lamplighter chatgpt sign-in` and `sign-out`: your ChatGPT plan in or out.

The app runs these, so each prints one line of JSON (`app/json_line.py`), and
its words for a person go to standard error.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import TextIO

from lamplighter.adapters.chatgpt import (
    ChatGptPlan,
    PlanSignInParts,
    chatgpt_sign_in,
)
from lamplighter.app.json_line import failed, worked
from lamplighter.core import escaped
from lamplighter.ports import Failure


@dataclass(frozen=True, slots=True)
class PlanCommandParts:
    """The plan, what a sign-in in the browser needs, and where the lines go."""

    plan: ChatGptPlan
    browser: PlanSignInParts
    out: TextIO
    say: Callable[[str], None]


async def plan_sign_in(parts: PlanCommandParts) -> int:
    """Sign in to ChatGPT in the browser, save the sign-in, and give the exit code."""
    app = await parts.plan.app()
    if isinstance(app, Failure):
        return _refused(parts, "keychain_refused", app)
    found = await chatgpt_sign_in(app, parts.browser)
    if isinstance(found, Failure):
        return _refused(parts, "not_signed_in", found)
    unsaved = await parts.plan.save(found)
    if unsaved is not None:
        return _refused(parts, "not_saved", unsaved)
    parts.out.write(worked({}))
    return 0


async def plan_sign_out(parts: PlanCommandParts) -> int:
    """End the sign-in at OpenAI and here, and give the exit code."""
    left = await parts.plan.sign_out()
    if isinstance(left, Failure):
        return _refused(parts, "keychain_refused", left)
    if left is not None:
        parts.say(left)
    parts.out.write(worked({}))
    return 0


def _refused(parts: PlanCommandParts, reason: str, why: Failure) -> int:
    words = escaped(why.message)
    parts.say(words)
    parts.out.write(failed(reason, words))
    return 1
