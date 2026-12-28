// The job a question in a chat proposes, for the card that asks for the owner's
// yes and for the form that changes its details first.

import LinkRecords

/// The job an open question proposes, by its draft's name. A chat's
/// proposal is a question waiting for a yes, not a draft the service keeps,
/// so the jobs' list of drafts does not hold it.
public func jobsProposal(_ draft: String, open: [QuestionId: Question]) -> JobDraft? {
    open.values.lazy.compactMap(\.proposesJob).first { $0.draft == draft }
}

/// The new job a question proposes, or nil when it proposes none or changes
/// one there is.
public func newJob(in question: Question) -> JobDraft? {
    guard let draft = question.proposesJob, draft.before == nil else { return nil }
    return draft
}
