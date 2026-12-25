// The dashboard's view of the memory: the facts that wait for the owner's OK,
// those they have not confirmed for long, and those that runs looked up last.
// It never says that a fact shaped an answer, only that a run read it.

import Foundation
import LinkRecords
import Words

/// What the view draws.
public struct DashboardMemory: Sendable, Equatable {
    /// The facts no chat uses before the owner's OK.
    public let held: [MemoryHeldCard]
    /// The facts to look at again.
    public let toCheck: [DashboardFact]
    /// The facts looked up last, the newest first.
    public let lately: [DashboardUse]

    /// Whether no fact waits and none is to be looked at again.
    public var nothingToCheck: Bool { held.isEmpty && toCheck.isEmpty }
}

/// A fact to look at again.
public struct DashboardFact: Sendable, Equatable, Identifiable {
    /// The fact.
    public let id: MemoryId
    /// Its words.
    public let text: MarkedText
    /// "You last confirmed it on September 14."
    public let line: AppWords
}

/// The view from the list of facts as it was read so far, and the store's
/// chats.
public func dashboardMemory(
    _ read: ReadState<PagedList<MemoryListReturns>>, sessions: [SessionId: Session], now: Date,
    zone: DrawingZone
) -> SkillsRead<DashboardMemory> {
    switch read {
    case .notAsked, .loading: return .loading
    case .failed(let failure): return .failed(failure)
    case .loaded(let held):
        // Every page names the same facts to look at, and each is on one page.
        let again = Set(held.pages.flatMap(\.lookAgain))
        let facts = held.pages.flatMap(\.facts)
        return .shown(
            DashboardMemory(
                held: memoryHeld(facts, now: now, zone: zone),
                toCheck: facts.filter { again.contains($0.id) }.map {
                    dashboardFact($0, now: now, zone: zone)
                },
                lately: (held.pages.last?.lookedUp ?? []).map { found in
                    DashboardUse(
                        id: found.fact.id.rawValue, what: .fact(found.fact.text),
                        opens: .memoryFact(found.fact.id),
                        chat: sessions[found.session].map(chatName), session: found.session,
                        day: skillUsedOn(found.at.date, now: now, in: zone))
                }))
    }
}

private func dashboardFact(_ fact: Fact, now: Date, zone: DrawingZone) -> DashboardFact {
    let day = MemoryDays.onNear(fact.confirmedAt.date, now: now, in: zone)
    return DashboardFact(
        id: fact.id, text: fact.text,
        line: fact.saidBy == "you"
            ? "You last confirmed it \(day)." : "It was last confirmed \(day).")
}
