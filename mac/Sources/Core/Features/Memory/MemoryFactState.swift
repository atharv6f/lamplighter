// One fact, on its own page or open in its place in the list. A fact that
// waits for the owner's OK shows the text it came from with "Keep" and
// "Discard". Any other fact shows where it came from, the chat that looked it
// up last, and the controls that change or forget it. Its state is built from
// `memory.get` and the store's chats.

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
    /// Who said it, in which chat and when.
    public let from: [MemoryPiece]
    /// The chat it came from, which its name in `from` opens. Nil for a fact
    /// from no chat, or from one this app has not read.
    public let chat: SessionId?
    /// The words it came from, when they were kept.
    public let quote: MarkedText?
    /// That outside text came before it, or how long it is unconfirmed, when
    /// either is so.
    public let note: AppWords?
    /// The outside text it came from, for a fact the owner kept after
    /// outside text.
    public let source: MarkedText?
    /// The chat that looked it up last. Being given it at a chat's start is no
    /// use worth telling: most chats are.
    public let lastUse: MemoryUse?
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

/// The chat a held fact came from.
public struct MemoryChat: Sendable, Equatable {
    /// The chat, which "Open" opens.
    public let session: SessionId
    /// Its name, or its id when this app has not read it, and when the fact
    /// was made.
    public let title: [MemoryPiece]
}

/// The last run that looked the fact up.
public struct MemoryUse: Sendable, Equatable {
    /// The chat the run was in.
    public let session: SessionId
    /// "Last looked up in", the chat's name and the day.
    public let line: [MemoryPiece]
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
    let when = MemoryDays.near(made, now: now, in: zone) + " at " + clockTime(made, in: zone)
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
    let unconfirmed = MemoryDays.days(from: fact.confirmedAt.date, to: now, in: zone)
    let looksAgain = fact.status == .active && unconfirmed >= memoryLookAgainDays
    let chat = fact.session.flatMap { sessions[$0] }
    return MemoryFactPage(
        id: fact.id, text: fact.text, from: from(fact, chat, zone), chat: chat?.id,
        quote: fact.quote, note: note(fact, looksAgain: looksAgain, zone),
        source: fact.readOutside ? answer.source : nil,
        lastUse: lastUse(answer.usedIn, sessions, now: now, zone), inUse: inUse(fact),
        looksAgain: looksAgain, kind: fact.memoryType, isPrivate: fact.private)
}

/// "You said so in the chat "Flights to Porto" on November 3." The name of a
/// chat is often a whole sentence, so it stands in quotes.
private func from(_ fact: Fact, _ chat: Session?, _ zone: DrawingZone) -> [MemoryPiece] {
    let said: AppWords = fact.saidBy == "you" ? "You said so" : "Lamplighter put it forward"
    let when: AppWords = " on \(dayAndWholeMonth(fact.createdAt.date, in: zone))."
    guard let chat else { return [.words(said + when)] }
    return [.words(said + " in the chat \""), .chat(chatName(chat)), .words("\"" + when)]
}

private func note(_ fact: Fact, looksAgain: Bool, _ zone: DrawingZone) -> AppWords? {
    var lines: [AppWords] = []
    if fact.readOutside { lines.append(MemoryWords.cameAfterOutside) }
    if fact.private { lines.append(MemoryWords.onlyPrivate + ".") }
    if looksAgain {
        let since = dayAndWholeMonth(fact.confirmedAt.date, in: zone)
        lines.append("You last confirmed it on \(since).")
    }
    return lines.isEmpty ? nil : .joined(lines, separator: " ")
}

private func lastUse(
    _ uses: [FactUse], _ sessions: [SessionId: Session], now: Date, _ zone: DrawingZone
) -> MemoryUse? {
    let last = uses.filter(\.lookedUp).max { $0.at.date < $1.at.date }
    return last.map { use in
        let day = MemoryDays.onNear(use.at.date, now: now, in: zone)
        return MemoryUse(
            session: use.session,
            line: [
                .words("Last looked up \(day) in the chat \""),
                chatPiece(use.session, sessions), .words("\"."),
            ])
    }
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
