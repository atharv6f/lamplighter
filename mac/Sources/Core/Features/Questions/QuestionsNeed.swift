// What stands over a chat's message box because the owner is asked something:
// a question for a yes, or one only they can answer, with ready answers. It is
// worked out from the session alone, so a page that is no chat of its own can
// draw the same card for the chat it works in.

import LinkRecords
import Words

/// What the owner is asked in one chat, newest need first in line.
public enum QuestionsNeed: Sendable, Equatable {
    /// A yes or a no. The run waits for it.
    case question(Question)
    /// Something only the owner knows. The run ended with it, and the answer
    /// starts the next.
    case choice(ChoiceItem)
}

/// What the owner is asked in the chat now. A question for a yes comes before
/// a choice: its run is stopped until the answer, and it closes by itself.
/// `isAnswered` says whether an answer to the choice is on its way from here.
@MainActor public func questionsNeed(
    of session: SessionId, store: Store, isAnswered: (ItemId) -> Bool = { _ in false }
) -> QuestionsNeed? {
    let open = store.openQuestions.values.filter { $0.session == session }
    if let question = open.min(by: { ($0.at.date, $0.id.rawValue) < ($1.at.date, $1.id.rawValue) })
    {
        return .question(question)
    }
    guard let choice = openChoice(in: store.timelines[session]?.items ?? []) else { return nil }
    // A message in the inbox may be its answer, which closes it once read.
    let waits = store.waiting.contains {
        $0.session.id == session && $0.message.answers == choice.id && !$0.message.takenBack
    }
    return waits || isAnswered(choice.id) ? nil : .choice(choice)
}

/// The newest thing asked that nothing has answered.
private func openChoice(in items: [Item]) -> ChoiceItem? {
    for case .choice(let choice) in items.reversed() {
        return choice.ending == nil ? choice : nil
    }
    return nil
}

/// The page something handed over is finished on.
public struct HandedPage: Sendable, Equatable {
    /// The address the press opens.
    public let address: String
    /// The site.
    public let host: String
    /// The whole address, when it holds more than the site: more than its name
    /// can then carry a word to its owner, so it is shown before the press.
    public let wholeAddress: String?
    /// The words of the web search, when the page is one.
    public let search: MarkedText?
    /// The press that opens it.
    public let press: AppWords
}

/// The page of something handed over. Nil when its address does not pass the
/// check every address of the app passes, and nothing is offered to press.
public func handedPage(_ handed: HandedItem) -> HandedPage? {
    guard let page = checkedWebAddress(handed.opens) else { return nil }
    let site = "https://" + page.host
    return HandedPage(
        address: page.text, host: page.host,
        wholeAddress: [site, site + "/"].contains(page.text) ? nil : page.text,
        search: handed.search,
        press: handed.search == nil ? QuestionsChoiceWords.open : QuestionsChoiceWords.search)
}

/// The words of the card of something only the owner knows, and of what only
/// they can finish.
public enum QuestionsChoiceWords {
    /// The press that leaves it unanswered.
    public static let skip: AppWords = "Skip"
    /// What Skip sends. The service takes these words and no others.
    public static let skipped: AppWords = "Skip this one."
    /// Under the answers.
    public static let orType: AppWords = "Or type your answer below."
    /// Under something handed over. It vouches for nothing.
    public static let notDone: AppWords = "Not done yet. Only you can finish this."
    /// In place of the press, for an address the app does not open.
    public static let cannotOpen: AppWords = "Its address cannot be opened from here."
    /// The press that opens the page in the owner's browser.
    public static let open: AppWords = "Open"
    /// The press that opens a web search in the owner's browser.
    public static let search: AppWords = "Search the web"
    /// Before the words a web search is for.
    public static let searchFor: AppWords = "A web search for"
}
