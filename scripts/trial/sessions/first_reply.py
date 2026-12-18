"""The `first-reply` session: 60 made-up messages on the local model, one at a time.

Once the trial is quiet, the messages go through the owner link over 6 chats
of 10, each sent 30 seconds after the one before ended, so the model is
idle as each comes, as it is when you write. A run left open by a session
stopped hard before would otherwise share the model with the first
messages. The caller does the install, the stop, the timing and the
report.
"""

from dataclasses import dataclass

from scripts.trial.first_reply_plan import FirstReplyPlan
from scripts.trial.link_client import Talk, say
from scripts.trial.sessions.kills import Trial, wait_quiet

# How long after a message ended the next is sent.
AFTER_S = 30.0


@dataclass(frozen=True, slots=True)
class Played:
    """What the session saw: one talk for each chat, and whether each message ended.

    `quiet` says whether the trial was quiet before the first message.
    `ended` is in the plan's order, chat by chat.
    """

    quiet: bool
    talks: tuple[Talk, ...]
    ended: tuple[bool, ...]


async def play_first_reply(trial: Trial, plan: FirstReplyPlan) -> Played:
    """Wait for quiet, then send each chat's messages in its own session, in turn."""
    quiet = await wait_quiet(trial)
    talks: list[Talk] = []
    ended: list[bool] = []
    for chat in plan.chats:
        talk = Talk()
        talks.append(talk)
        for line in chat:
            # Every message but the very first waits, across chats too.
            if ended:
                await trial.clock.sleep(AFTER_S)
            ended.append(await say(trial.connect, trial.clock, trial.read, talk, line))
    return Played(quiet, tuple(talks), tuple(ended))
