// Whether a chat is one that sets up a job. `session.start` takes only the
// owner's first message, so a chat carries no mark of what it was started
// for. It sets up a job while the agent's proposal of one waits for the
// owner's answer, and only then does "Fill in a form instead" sit above its
// composer.

import LinkRecords

/// Whether an open question of the chat proposes a job.
public func chatProposesAJob(_ session: SessionId, open: [QuestionId: Question]) -> Bool {
    open.values.contains { $0.session == session && $0.proposesJob != nil }
}
