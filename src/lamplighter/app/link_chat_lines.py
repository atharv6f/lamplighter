"""What a terminal chat on the owner link prints for the records the service sends.

The terminal draws its own lines from the same records the app gets: a
reply as its text, a question with how to answer it at the keyboard, and
a progress line as each model call and each tool call begins.
"""

from dataclasses import dataclass, field

from lamplighter.core import question_text
from lamplighter.ports import Outbound
from lamplighter.ports import owner_records as records

CODE_LINE = "This one needs the code. Type {code} to run it once."
APP_ONLY = (
    "This one needs the stronger confirmation, which only the Mac app can give."
    " Answer it there, or type no."
)
MODEL_CALL = "[model call {step}]"
TOOL_CALL = "[tool {tool}]"


def reply_out(session_id: str, reply: records.ReplyItem) -> Outbound:
    """Give a reply or a notice as the terminal shows it: a notice in brackets."""
    return Outbound(
        # The row's id is for the receipt: the terminal shows only text.
        out_id="",
        session_id=session_id,
        kind="reply" if reply.reply_kind == "reply" else "notice",
        text=reply_text(reply),
        maybe_duplicate=reply.maybe_repeat,
    )


def reply_text(reply: records.ReplyItem) -> str:
    """Give a reply's words with its footer under them, as the phone shows it."""
    if reply.footer is None:
        return reply.text.text
    return f"{reply.text.text}\n\n{reply.footer.text}"


def question_out(session_id: str, question: records.Question, again: bool) -> Outbound:
    """Give a question as the terminal shows it, with the code a strong yes needs.

    `again` marks a question shown before, as one open when you attach.
    """
    text = question_text(question.summary.text, question.expires_at)
    if question.level == "strong":
        text = f"{text}\n{strong_line(question)}"
    return Outbound(
        out_id="",
        session_id=session_id,
        kind="approval_request",
        text=text,
        maybe_duplicate=again,
    )


def strong_line(question: records.Question) -> str:
    """Say how to give a strong yes here: its code, or only in the app."""
    if question.code is None:
        return APP_ONLY
    return CODE_LINE.format(code=question.code)


@dataclass
class RunProgress:
    """The progress lines of one session's runs, each said once.

    A run's first model call begins with the run. The next begins once
    every tool call of the one before has ended, as the model is called
    again with their results.
    """

    shown: set[tuple[str, int]] = field(default_factory=set[tuple[str, int]])
    tools: set[str] = field(default_factory=set[str])
    open_steps: dict[str, dict[int, set[str]]] = field(
        default_factory=dict[str, dict[int, set[str]]]
    )

    def run_began(self, run: records.Run) -> list[str]:
        """Give the line of a run's first model call, once, while it is the first.

        A run first seen after a model call ended has its later calls'
        lines only.
        """
        if run.state != "working" or (run.totals is not None and run.totals.steps):
            return []
        return self._model_call(run.id, 1)

    def step_seen(self, step: records.StepItem, working: bool) -> list[str]:
        """Give the lines a tool call brings: its own, then the next model call's.

        `working` says whether its run still works, so a run that ended
        gets no line of a model call it will not make.
        """
        lines: list[str] = []
        if step.id not in self.tools:
            self.tools.add(step.id)
            lines.append(TOOL_CALL.format(tool=step.tool))
        open_ones = self.open_steps.setdefault(step.run, {}).setdefault(
            step.step, set[str]()
        )
        if step.ended_at is None:
            open_ones.add(step.id)
            return lines
        open_ones.discard(step.id)
        if not open_ones and working:
            lines.extend(self._model_call(step.run, step.step + 1))
        return lines

    def _model_call(self, run_id: str, number: int) -> list[str]:
        if (run_id, number) in self.shown:
            return []
        self.shown.add((run_id, number))
        return [MODEL_CALL.format(step=number)]
