// One fact, open in its place on the memory page. It says where the fact came
// from. A fact that waits for the owner's OK also shows the text it came after,
// and any other has the controls that change or forget it. Its state is built
// from `memory.get` and the store's chats.

import Foundation
import LinkRecords
import Words

/// What an open fact shows.
public enum MemoryFactState: Sendable, Equatable {
    /// The fact has not come.
    case loading
    /// The fact could not be read.
    case failed(ReadFailure)
    /// The fact.
    case fact(MemoryFactPage)
}

/// An open fact.
public struct MemoryFactPage: Sendable, Equatable {
    /// The fact.
    public let id: MemoryId
    /// The fact's words.
    public let text: MarkedText
    /// Where it came from: the chat and the day, or that the owner typed it.
    public let from: [MemoryPiece]
    /// What the line opens: the chat, at the message that says the fact when
    /// there is one. Nil for a fact from no chat, or from one deleted since.
    public let opens: Route?
    /// What else is worth knowing of it, when anything is.
    public let note: AppWords?
    /// The outside text it came after, for a fact that came after any.
    public let source: MemorySource?
    /// Whether it is used. Only a fact in use has controls here.
    public let inUse: MemoryInUse
    /// Whether "Still true" is offered: the fact was last confirmed 90 days
    /// ago or more.
    public let looksAgain: Bool
    /// What a correction copies from the fact.
    public let kind: MemoryType
    /// Whether only models on this Mac are given the fact, which the owner can
    /// change with one press. Nothing is said of it while no paid model is set
    /// up, since every model is given it then.
    public let onlyOnThisMac: Bool
    /// The mark of the fact as shown.
    public let rev: Rev
}

/// The outside text a fact came after.
public enum MemorySource: Sendable, Equatable {
    /// The text.
    case text(MarkedText)
    /// It is not there any more, as when its chat was deleted.
    case notKept
}

/// Whether a fact is used.
public enum MemoryInUse: Sendable, Equatable {
    /// It is used, and can be changed or forgotten.
    case yes
    /// It waits for the owner's OK, which its card asks for.
    case waits
    /// It is not, with the app's words for why and the service's reason
    /// when it gave one.
    case no(AppWords, reason: MarkedText?)
}

/// How long a held fact waits for the owner before it is discarded.
let memoryHeldDays = 30

/// How long a fact goes unconfirmed before it is offered for another look.
let memoryLookAgainDays = 90

/// Builds an open fact from `memory.get` and the store's chats. `hasPaidModel`
/// says whether a paid model is set up.
public func memoryFactState(
    _ read: ReadState<MemoryGetReturns>, sessions: [SessionId: Session], hasPaidModel: Bool,
    now: Date, zone: DrawingZone
) -> MemoryFactState {
    switch read {
    case .notAsked, .loading: .loading
    case .failed(let failure): .failed(failure)
    case .loaded(let answer):
        .fact(
            factPage(
                answer, sessions: sessions, hasPaidModel: hasPaidModel, now: now, zone: zone))
    }
}

private func factPage(
    _ answer: MemoryGetReturns, sessions: [SessionId: Session], hasPaidModel: Bool, now: Date,
    zone: DrawingZone
) -> MemoryFactPage {
    let fact = answer.fact
    let onlyOnThisMac = fact.keptHere && hasPaidModel
    let unconfirmed = MemoryDays.days(from: fact.confirmedAt.date, to: now, in: zone)
    let looksAgain = fact.status == .active && unconfirmed >= memoryLookAgainDays
    return MemoryFactPage(
        id: fact.id, text: fact.text, from: from(answer, sessions, now: now, zone),
        opens: opens(answer),
        note: note(
            fact, onlyOnThisMac: onlyOnThisMac, looksAgain: looksAgain, now: now, zone),
        source: fact.readOutside ? answer.source.map { .text($0) } ?? .notKept : nil,
        inUse: inUse(fact), looksAgain: looksAgain, kind: fact.memoryType,
        onlyOnThisMac: onlyOnThisMac, rev: fact.factRev)
}

/// "From Flights to Porto, Sunday", or "You typed this on November 3".
private func from(
    _ answer: MemoryGetReturns, _ sessions: [SessionId: Session], now: Date, _ zone: DrawingZone
) -> [MemoryPiece] {
    let day = MemoryDays.made(answer.fact.createdAt.date, now: now, in: zone)
    guard let chat = answer.fact.session else {
        let isNear = day == "today" || day == "yesterday"
        return [.words("You typed this " + (isNear ? day : "on " + day))]
    }
    if answer.chatDeleted { return [.words("From a deleted chat, " + day)] }
    // The chats are read beside the facts, so its name can come a moment later.
    guard let session = sessions[chat] else { return [.words("From a chat, " + day)] }
    return [.words("From "), .chat(chatName(session)), .words(", " + day)]
}

private func opens(_ answer: MemoryGetReturns) -> Route? {
    guard let chat = answer.fact.session, !answer.chatDeleted else { return nil }
    return answer.saidIn.map { .chatAround(chat, $0) } ?? .chat(chat)
}

private func note(
    _ fact: Fact, onlyOnThisMac: Bool, looksAgain: Bool, now: Date, _ zone: DrawingZone
) -> AppWords? {
    var lines: [AppWords] = []
    // A fact that waits says so on its card.
    if fact.readOutside && fact.status == .active { lines.append(MemoryWords.cameAfterOutside) }
    if onlyOnThisMac { lines.append(MemoryWords.onlyOnThisMac) }
    if looksAgain {
        let since = MemoryDays.made(fact.confirmedAt.date, now: now, in: zone)
        lines.append("You last confirmed it on \(since).")
    }
    return lines.isEmpty ? nil : .joined(lines, separator: " ")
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
    case .quarantined:
        return .waits
    case .forgotten where given != nil:
        return .no("This fact was forgotten. No chat sees it.", reason: given)
    case .forgotten where own?.hasPrefix("forgotten: session ") == true:
        return .no(
            "You forgot every fact from the chat it came from. No chat sees it.", reason: nil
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
