// Whether a chat is one that sets up a job. `session.start` takes only the
// owner's first message, so a chat carries no mark of what it was started
// for. It sets up a job while the agent's proposal of one waits for the
// owner's answer, and only then does "Fill in a form instead" sit above its
// composer.

import LinkRecords

/// The job an open question proposes, by its draft's name. A chat's
/// proposal is a question waiting for a yes, not a draft the service keeps,
/// so the jobs' list of drafts does not hold it.
public func jobsProposal(_ draft: String, open: [QuestionId: Question]) -> JobDraft? {
    open.values.lazy.compactMap(\.proposesJob).first { $0.draft == draft }
}

/// Whether an open question of the chat proposes a job.
public func chatProposesAJob(_ session: SessionId, open: [QuestionId: Question]) -> Bool {
    open.values.contains { $0.session == session && $0.proposesJob != nil }
}
