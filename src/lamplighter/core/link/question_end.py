"""How the fold ends a session's open question, whatever ended it."""

from dataclasses import replace

from lamplighter.core.link.session_fold import Folded, SessionFold
from lamplighter.ports import owner_records as records


def end_question(
    fold: SessionFold,
    ending: records.QuestionEnding,
    at: records.Time,
    *,
    on: records.Place | None = None,
    answered_with: records.ProofKind | None = None,
    answered_key: str | None = None,
) -> Folded:
    """End the open question, clear any answer waiting, and free the session.

    A run that was asking goes back to work. A run that has ended stays
    ended. `on` is where the answer came from, None for an ending with no
    answer from the owner.
    """
    question, session = fold.question, fold.session
    if question is None or session is None:
        raise ValueError("only an open question of a session can end")
    question = replace(
        question,
        ending=ending,
        ended_at=at,
        ended_on=on,
        answered_with=answered_with,
        answered_key=answered_key,
        answer_waiting=None,
    )
    session = replace(session, question=None)
    changes: list[records.Change] = [
        records.ItemChange(session=session.id, item=question)
    ]
    run = fold.run
    if run is not None and run.state == "asking":
        run = replace(run, state="working")
        changes.append(records.RunChange(run=run))
    changes.append(records.SessionChange(session=session))
    ended = replace(fold, session=session, run=run, question=None, waiting_press=None)
    return Folded(ended, tuple(changes), True)
