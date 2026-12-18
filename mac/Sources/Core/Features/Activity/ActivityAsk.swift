// A job's question, answered from the board on a page of its own above it:
// "flat-rota is asking", then the question's ask card. The page draws the
// question only while it is in the store's open questions. Once it is
// answered, closes or is set aside, the page gives way to the board again,
// where the card has moved on.

import LinkRecords

/// The page that answers one job's question.
public struct ActivityAskState: Sendable, Equatable {
    /// The job that asks, for the title.
    public let job: JobId
    /// The question, as the store holds it now.
    public let question: Question
}

/// The question a picture's fixture opens, from its `activity.ask`:
/// `"qst_..."`. Anything else opens none.
public func activityAsking(_ local: Json?) -> QuestionId? {
    guard case .string(let id) = local else { return nil }
    return QuestionId(rawValue: id)
}

/// The page for the question the board opened, while it is still an open
/// question of a job. Nil gives the board back.
@MainActor public func activityAskState(_ asking: QuestionId, store: Store) -> ActivityAskState? {
    guard let question = store.openQuestions[asking], let job = question.job else { return nil }
    return ActivityAskState(job: job.job, question: question)
}
