// The memory page: a card for each fact that waits for the owner's OK, and
// the facts in use as one list, under what each is about or under when it was
// made. Its state is built from the reads it named; the builder keeps nothing.

import Foundation
import LinkRecords
import Words

/// What the memory page shows.
public struct MemoryState: Sendable, Equatable {
    /// A card for each fact held until the owner decides, newest first as
    /// the list gives them.
    public let held: [MemoryHeldCard]
    /// The facts in use, or why they are not shown.
    public let list: MemoryList
    /// The unreadable files of the memory folder, each as the service named
    /// it.
    public let unreadable: [RecordText]
}

/// A fact that waits for the owner's OK, as its card draws it.
public struct MemoryHeldCard: Sendable, Equatable, Identifiable {
    /// The fact.
    public let id: MemoryId
    /// The fact's words.
    public let text: MarkedText
    /// Why it waits, and since when.
    public let line: AppWords
    /// The fact as the card drew it, which "Keep" and "Discard" pass back.
    public let shown: Rev
}

/// The facts in use, as the page shows them.
public enum MemoryList: Sendable, Equatable {
    /// The first page has not come.
    case loading
    /// The first page could not be read.
    case failed(ReadFailure)
    /// The facts under their headings, and how reading the rest stands. No
    /// group is empty.
    case groups([MemoryGroup], more: MorePages)
}

/// The facts under one heading.
public struct MemoryGroup: Sendable, Equatable, Identifiable {
    /// What the facts are about, or when they were made.
    public let heading: MemoryHeading
    /// The facts, newest first.
    public let rows: [MemoryRow]

    /// The heading, which no other group of the list has.
    public var id: MemoryHeading { heading }
}

/// What stands over a group of facts.
public enum MemoryHeading: Sendable, Hashable {
    /// The app's words.
    case words(AppWords)
    /// A folder of the owner's, by its id and its name.
    case folder(FolderId, RecordText)
}

/// One fact of the list.
public struct MemoryRow: Sendable, Equatable, Identifiable {
    /// The fact.
    public let id: MemoryId
    /// The fact's words.
    public let text: MarkedText
    /// A word on it, when there is one: that it should be looked at again, or
    /// that only private chats see it.
    public let note: AppWords?
    /// The day it was made.
    public let day: AppWords
}

/// What the page puts the facts under.
public enum MemoryOrder: Sendable, Equatable {
    /// What each is about.
    case subject
    /// When each was made.
    case date
}

/// Builds the memory page's state from the list as it was read so far, and the
/// store's chats and folders, which say where a fact belongs.
@MainActor public func memoryState(
    _ read: ReadState<PagedList<MemoryListReturns>>, by order: MemoryOrder, store: Store,
    now: Date, zone: DrawingZone
) -> MemoryState {
    var pages: [MemoryListReturns] = []
    if case .loaded(let held) = read { pages = held.pages }
    let facts = pages.flatMap(\.facts)
    let list: MemoryList =
        switch read {
        case .notAsked, .loading: .loading
        case .failed(let failure): .failed(failure)
        case .loaded(let held):
            .groups(
                MemoryGrouping(
                    facts: facts.filter { $0.status != .quarantined },
                    lookAgain: Set(pages.flatMap(\.lookAgain)), now: now, zone: zone
                ).groups(by: order, store: store),
                more: held.more)
        }
    return MemoryState(
        held: memoryHeld(facts, now: now, zone: zone),
        // Every page names the same files.
        list: list, unreadable: (pages.last?.unreadable ?? []).map { RecordText($0) })
}

/// A card for each fact that waits for the owner's OK, in the list's order.
func memoryHeld(_ facts: [Fact], now: Date, zone: DrawingZone) -> [MemoryHeldCard] {
    facts.filter { $0.status == .quarantined }.map { heldCard($0, now: now, zone: zone) }
}

private func heldCard(_ fact: Fact, now: Date, zone: DrawingZone) -> MemoryHeldCard {
    let when = MemoryDays.onNear(fact.createdAt.date, now: now, in: zone)
    // The service holds a fact for one of two reasons, and knows neither
    // way that the owner did not say it: only that outside text came first,
    // or that no quote of their words was found.
    let line: AppWords =
        (fact.readOutside
            ? "It came after text from outside, read \(when), so check that it's true."
            : "It was put forward \(when) without a quote from you.")
        + " No chat uses it until you decide."
    return MemoryHeldCard(id: fact.id, text: fact.text, line: line, shown: fact.factRev)
}

/// Whether a memory page's control shows its working dot: only while its
/// act is on its way. Once no answer came the act is not over, but the lines
/// under the control say so and offer to try again, so the control rests.
public func memoryActIsOnItsWay(_ state: ActState?) -> Bool {
    switch state {
    case .sending, .confirming, .proving: true
    default: false
    }
}
