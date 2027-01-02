// What a thing that needs the owner says of itself, in one line: the question
// a chat asks, what a job's run left them to do, or the app's own words.

import LinkRecords
import Words

/// A line about something that needs the owner.
public enum NeedsYouText: Sendable, Equatable {
    /// An open question, as its card asks it.
    case question(QuestionHeading)
    /// Someone else's words: Lamplighter's own question to the owner, what a
    /// run said, or the service's line for a kind this app does not know.
    case marked(MarkedText)
    /// The app's words.
    case words(AppWords)
    /// The app's words with the name of an app in them.
    case pieces([MemoryPiece])
}

/// What the entry needs, for its line in the side menu and its card's title.
@MainActor func needsYouText(_ entry: AttentionEntry, in store: Store) -> NeedsYouText {
    if let question = entry.question.flatMap({ store.openQuestions[$0] }) {
        return .question(question.heading)
    }
    switch entry.kind {
    case .question: return .words(NeedsYouWords.asks)
    case .choice:
        let choice = entry.session.flatMap { store.sessions[$0]?.choice }
        return choice.map { .marked($0.question) } ?? .words(NeedsYouWords.asks)
    case .connect:
        return entry.app.map { .pieces(connectLine($0)) } ?? .marked(entry.line)
    case .failedRun:
        return .words(entry.job == nil ? NeedsYouWords.answerFailed : NeedsYouWords.runFailed)
    case .unfinishedRun:
        return entry.said.map { .marked($0) } ?? .words(NeedsYouWords.runUnfinished)
    case .jobOver: return .words(NeedsYouWords.saysItIsFinished)
    case .connectorHeldBack: return .words(NeedsYouWords.toolsChanged)
    case .signInEnding: return .words(NeedsYouWords.signInAgain)
    case .keptMessage: return .words(NeedsYouWords.messageKept)
    default: return .marked(entry.said ?? entry.line)
    }
}

/// "Connect Slack?", or whether a job may use the Slack that is there already.
private func connectLine(_ app: AppNeeded) -> [MemoryPiece] {
    app.server == nil ? ConnectHereWords.connectIt(app) : ConnectHereWords.useIt(app)
}

/// Why, under a card's title: what goes wrong without the owner, or how the
/// run failed. Nil when the title says it all.
func needsYouWhy(_ entry: AttentionEntry) -> NeedsYouText? {
    entry.kind == .failedRun ? entry.said.map { .marked($0) } : entry.otherwise.map { .marked($0) }
}
