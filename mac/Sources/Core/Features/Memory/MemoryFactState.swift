// One fact's page. A fact that waits for the owner's OK shows the text it
// came from with "Keep" and "Discard". Any other fact shows where it came
// from, the replies it shaped, and the controls that correct or forget it.
// Its state is built from `memory.get` and the store's chats.

import Foundation
import LinkRecords
import Words

/// What one fact's page shows.
public enum MemoryFactState: Sendable, Equatable {
    /// The fact has not come.
    case loading
    /// The fact could not be read.
    case failed(ReadFailure)
    /// A fact held until the owner decides.
    case held(MemoryHeldPage)
    /// A fact in use, or one that is no longer used.
    case fact(MemoryFactPage)
}

/// A held fact's page.
public struct MemoryHeldPage: Sendable, Equatable {
    /// The fact.
    public let id: MemoryId
    /// The fact's words, as the page's title.
    public let text: MarkedText
    /// Why it is held: outside text came before it, or no quote of the
    /// owner's words was found for it.
    public let lead: AppWords
    /// The chat it came from, which the page opens, when the service names
    /// one.
    public let chat: MemoryChat?
    /// Whether outside text came before it. Only then does the page show
    /// the text it came from, and warn that such text can mislead.
    public let cameAfterOutside: Bool
    /// The outside text it came from, when the service kept it.
    public let source: MarkedText?
    /// Where that text came from, as its box names it.
    public let sourceLabel: AppWords
    /// Under "Keep" and "Discard".
    public let foot: AppWords
    /// The fact as the page drew it, which "Keep" and "Discard" pass back.
    public let shown: Rev
}

/// The page of a fact that is not held.
public struct MemoryFactPage: Sendable, Equatable {
    /// The fact.
    public let id: MemoryId
    /// The fact's words, as the page's title.
    public let text: MarkedText
    /// The words it came from, when they were kept, with who said them and
    /// where.
    public let quote: MemoryQuote?
    /// Whether outside text came before it, and when it was last confirmed.
    public let note: AppWords
    /// The outside text it came from, for a fact the owner kept after
    /// outside text.
    public let source: MarkedText?
    /// The runs that had it, newest first.
    public let usedIn: [MemoryUse]
    /// Whether it is still used. A fact that is not has no controls.
    public let inUse: MemoryInUse
    /// Whether the page offers "It still holds": the fact was last
    /// confirmed 90 days ago or more.
    public let looksAgain: Bool
    /// What a correction copies from the fact.
    public let kind: MemoryType
    /// Whether only private chats see the fact, which a correction keeps.
    public let isPrivate: Bool
}

/// The words a fact came from.
public struct MemoryQuote: Sendable, Equatable {
    /// Who said them, when, and in which chat.
    public let label: [MemoryPiece]
    /// The words.
    public let words: MarkedText
}

/// The chat a held fact came from.
public struct MemoryChat: Sendable, Equatable {
    /// The chat, which "Open" opens.
    public let session: SessionId
    /// Its name, or its id when this app has not read it, and when the fact
    /// was made.
    public let title: [MemoryPiece]
}

/// One run that had the fact.
public struct MemoryUse: Sendable, Equatable {
    /// The chat the run was in.
    public let session: SessionId
    /// The chat's name and the day of the run.
    public let title: [MemoryPiece]
    /// How the run had it.
    public let detail: AppWords
}

/// Whether a fact is still used.
public enum MemoryInUse: Sendable, Equatable {
    /// It is used, and the page offers to correct or forget it.
    case yes
    /// It is not, with the app's words for why and the service's reason
    /// when it gave one.
    case no(AppWords, reason: MarkedText?)
}

/// How long a held fact waits for the owner before it is discarded.
let memoryHeldDays = 30

/// How long a fact goes unconfirmed before it is offered for another look.
let memoryLookAgainDays = 90

/// Builds one fact's page from `memory.get` and the store's chats.
public func memoryFactState(
    _ read: ReadState<MemoryGetReturns>, sessions: [SessionId: Session], now: Date,
    zone: DrawingZone
) -> MemoryFactState {
    switch read {
    case .notAsked, .loading:
        return .loading
    case .failed(let failure):
        return .failed(failure)
    case .loaded(let answer) where answer.fact.status == .quarantined:
        return .held(heldPage(answer, sessions: sessions, now: now, zone: zone))
    case .loaded(let answer):
        return .fact(factPage(answer, sessions: sessions, now: now, zone: zone))
    }
}

private func heldPage(
    _ answer: MemoryGetReturns, sessions: [SessionId: Session], now: Date, zone: DrawingZone
) -> MemoryHeldPage {
    let fact = answer.fact
    let made = fact.createdAt.date
    let when = MemoryDays.near(made, now: now, in: zone) + " " + clockTime(made, in: zone)
    let outside = fact.readOutside
    return MemoryHeldPage(
        id: fact.id, text: fact.text,
        lead: outside ? MemoryWords.heldLead : MemoryWords.heldWithoutQuoteLead,
        chat: fact.session.map {
            MemoryChat(session: $0, title: [chatPiece($0, sessions), .words(", \(when)")])
        },
        cameAfterOutside: outside, source: outside ? answer.source : nil,
        sourceLabel: "From outside: read before this fact was made, \(when)",
        foot: outside ? MemoryWords.heldFoot : MemoryWords.heldWithoutQuoteFoot,
        shown: fact.factRev)
}

private func factPage(
    _ answer: MemoryGetReturns, sessions: [SessionId: Session], now: Date, zone: DrawingZone
) -> MemoryFactPage {
    let fact = answer.fact
    let confirmed = MemoryDays.day(fact.confirmedAt.date, in: zone)
    let outside: AppWords =
        fact.readOutside
        ? "Outside text had been read before it, so no chat is given it at its start."
        : "Nothing from outside had been read before it."
    let unconfirmed = MemoryDays.days(from: fact.confirmedAt.date, to: now, in: zone)
    return MemoryFactPage(
        id: fact.id, text: fact.text,
        quote: fact.quote.map { MemoryQuote(label: quoteLabel(fact, sessions, zone), words: $0) },
        note: outside + " Last confirmed on \(confirmed).",
        source: fact.readOutside ? answer.source : nil,
        usedIn: answer.usedIn.map { use(of: $0, sessions, zone) },
        inUse: inUse(fact),
        looksAgain: fact.status == .active && unconfirmed >= memoryLookAgainDays,
        kind: fact.memoryType, isPrivate: fact.private)
}

/// "You, 3 November, in the chat" and the chat's name.
private func quoteLabel(_ fact: Fact, _ sessions: [SessionId: Session], _ zone: DrawingZone)
    -> [MemoryPiece]
{
    let who: AppWords = fact.saidBy == "you" ? "You" : "Lamplighter"
    let day = MemoryDays.day(fact.createdAt.date, in: zone)
    guard let id = fact.session, let session = sessions[id] else {
        return [.words("\(who), \(day)")]
    }
    return [.words("\(who), \(day), in the chat "), .chat(chatName(session))]
}

private func use(of use: FactUse, _ sessions: [SessionId: Session], _ zone: DrawingZone)
    -> MemoryUse
{
    let day = MemoryDays.day(use.at.date, in: zone)
    return MemoryUse(
        session: use.session, title: [chatPiece(use.session, sessions), .words(", \(day)")],
        detail: use.lookedUp ? "The run looked it up." : "The run was given it at its start.")
}

/// A chat's name, or its id when this app has not read the chat.
private func chatPiece(_ session: SessionId, _ sessions: [SessionId: Session]) -> MemoryPiece {
    sessions[session].map { .chat(chatName($0)) }
        ?? .record(RecordText(session.rawValue, look: .mono))
}

private func inUse(_ fact: Fact) -> MemoryInUse {
    // A reason in Lamplighter's own words, such as "expired", is a field's
    // value: it picks the line and is never drawn. Other words, a chat's or
    // the ones typed with a forget in Terminal, are drawn as they came.
    let given = fact.reason.flatMap { $0.source == .harness ? nil : forgetWords($0) }
    let own = fact.reason.flatMap { $0.source == .harness ? $0.text : nil }
    switch fact.status {
    case .active:
        return .yes
    case .forgotten where given != nil:
        return .no("This fact was forgotten. No chat sees it.", reason: given)
    case .forgotten where own?.hasPrefix("forgotten: session ") == true:
        return .no(
            "You forgot the chat it came from, and this fact with it. No chat sees it.", reason: nil
        )
    case .forgotten:
        return .no("You forgot this fact. No chat sees it.", reason: nil)
    case .rejected where own == "expired":
        return .no(
            "It waited \(memoryHeldDays) days for your OK, so it was discarded. No chat sees it.",
            reason: nil)
    case .rejected:
        return .no("You discarded this fact. No chat sees it.", reason: given)
    case .replaced:
        return .no("A newer fact replaced this one. No chat sees it.", reason: given)
    // A status this app does not know is not taken for one in use.
    default:
        return .no("This fact is not in use.", reason: given)
    }
}

/// The words given with a forget, without the "forgotten: " the service
/// puts before them. A text with characters a reader cannot see, or one cut
/// short, is kept whole, since those are counted from its start.
private func forgetWords(_ reason: MarkedText) -> MarkedText {
    let lead = "forgotten: "
    guard reason.text.hasPrefix(lead), reason.unseen.isEmpty, !reason.cut else { return reason }
    return MarkedText(
        text: String(reason.text.dropFirst(lead.count)), source: reason.source, unseen: [],
        cut: false)
}
