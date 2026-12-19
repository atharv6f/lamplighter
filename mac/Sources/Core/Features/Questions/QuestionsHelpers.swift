// The helpers working for a chat, as the chat draws them over its composer,
// "ChatReader": a line for each helper at work, and its open question. A
// helper is a session of its own, started by one step of the chat's run;
// its question names the chat as its parent, and the chat answers it.

import LinkRecords
import Words

/// One helper at work for a chat.
public struct QuestionsHelper: Sendable, Equatable {
    /// The helper's own session.
    public let session: SessionId
    /// The line that says what works for the chat.
    public let words: AppWords
    /// Its open question, when it asks one.
    public let question: Question?
}

/// The tool whose step starts the browser reader, from the service's table of
/// helper kinds.
let questionsReaderTool = "read_pages"

/// The helpers at work for `chat`, oldest first, each with its open
/// question. The chat's items say which step started each helper, and so
/// whether it is the browser reader.
public func questionsHelpers(
    of chat: SessionId, sessions: [SessionId: Session], open: [QuestionId: Question],
    items: [Item]
) -> [QuestionsHelper] {
    let atWork: Set<SessionState> = [.working, .asking]
    return sessions.values
        .filter { $0.parent == chat && atWork.contains($0.state) }
        .sorted { ($0.startedAt.date, $0.id.rawValue) < ($1.startedAt.date, $1.id.rawValue) }
        .map { helper in
            QuestionsHelper(
                session: helper.id,
                words: startedBy(helper.id, in: items)?.tool == questionsReaderTool
                    ? QuestionsHelperWords.reader : QuestionsHelperWords.helper,
                question: helper.question.flatMap { open[$0] })
        }
}

/// The chat's step that started the helper, when the chat holds it.
private func startedBy(_ helper: SessionId, in items: [Item]) -> StepItem? {
    for item in items {
        if case .step(let step) = item, step.helper == helper { return step }
    }
    return nil
}

/// The words of a helper at work.
public enum QuestionsHelperWords {
    /// The browser reader.
    public static let reader: AppWords = "A reader is working for this chat, in a locked browser."
    /// Any other helper, or one whose starting step the chat does not hold.
    public static let helper: AppWords = "A helper is working for this chat."
}
