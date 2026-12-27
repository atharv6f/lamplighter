// The memory page: a card for each fact that waits for the owner's OK, and
// the facts in use as one list, under what each is about or under the day it
// was made, with those the owner looks for only. Its state is built from the
// reads it named; the builder keeps nothing.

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
    /// The fact the page was opened at, when it is neither a card nor a row:
    /// one that is no longer in use.
    public let outOfUse: MemoryId?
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
    /// Why it waits.
    public let line: AppWords
    /// Whether outside text came before it, which may have been written to
    /// mislead.
    public let cameAfterOutside: Bool
    /// The fact as the card drew it, which "Keep" and "No" pass back.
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
    /// Whether the owner forgot it on this page, which offers to undo that.
    public let isForgotten: Bool
}

/// What the page puts the facts under.
public enum MemoryOrder: Sendable, Equatable {
    /// What each is about.
    case subject
    /// When each was made.
    case date
}

/// What the memory page holds itself, beside its reads.
public struct MemoryShown: Sendable, Equatable {
    /// What the facts are put under.
    public var order: MemoryOrder
    /// What the owner typed in the page's search.
    public var search: String
    /// The fact the page was opened at.
    public var openedAt: MemoryId?
    /// The facts the owner forgot on this page, as they were.
    public var forgotten: [Fact]
    /// The facts whose "Forget" has no answer yet, as they were.
    public var leaving: [Fact]

    /// A page in this order that shows every fact, unless told otherwise.
    public init(
        by order: MemoryOrder, search: String = "", openedAt: MemoryId? = nil,
        forgotten: [Fact] = [], leaving: [Fact] = []
    ) {
        self.order = order
        self.search = search
        self.openedAt = openedAt
        self.forgotten = forgotten
        self.leaving = leaving
    }
}

/// Builds the memory page's state from the list as it was read so far, and the
/// store's chats and folders, which say where a fact belongs.
@MainActor public func memoryState(
    _ read: ReadState<PagedList<MemoryListReturns>>, _ shown: MemoryShown, store: Store,
    now: Date, zone: DrawingZone
) -> MemoryState {
    var pages: [MemoryListReturns] = []
    if case .loaded(let held) = read { pages = held.pages }
    let forgotten = Set(shown.forgotten.map(\.id))
    // As the page kept them, whether the list still holds them or not.
    let kept = shown.forgotten + shown.leaving
    let facts = pages.flatMap(\.facts).filter { fact in !kept.contains { $0.id == fact.id } } + kept
    let search = MemorySearch(shown.search)
    let found = facts.filter { search.finds($0.text.text) }
    let list: MemoryList =
        switch read {
        case .notAsked, .loading: .loading
        case .failed(let failure): .failed(failure)
        case .loaded(let held):
            .groups(
                MemoryGrouping(
                    facts: found.filter { $0.status != .quarantined },
                    lookAgain: Set(pages.flatMap(\.lookAgain)), forgotten: forgotten, now: now,
                    zone: zone
                ).groups(by: shown.order, store: store),
                more: held.more)
        }
    return MemoryState(
        // A held fact is forgotten by its "No", never by "Forget".
        held: memoryHeld(found),
        list: list, outOfUse: outOfUse(shown.openedAt, facts, list),
        // Every page names the same files.
        unreadable: (pages.last?.unreadable ?? []).map { RecordText($0) })
}

/// The fact the page was opened at, once the whole list is read and does not
/// hold it.
private func outOfUse(_ opened: MemoryId?, _ facts: [Fact], _ list: MemoryList) -> MemoryId? {
    guard let opened, case .groups(_, more: .end) = list,
        !facts.contains(where: { $0.id == opened })
    else { return nil }
    return opened
}

/// A card for each fact that waits for the owner's OK, in the list's order.
func memoryHeld(_ facts: [Fact]) -> [MemoryHeldCard] {
    facts.filter { $0.status == .quarantined }.map { fact in
        // The service holds a fact for one of two reasons, and knows neither
        // way that the owner did not say it: only that outside text came
        // first, or that no quote of their words was found.
        MemoryHeldCard(
            id: fact.id, text: fact.text,
            line: fact.readOutside ? MemoryWords.heldAfterOutside : MemoryWords.heldWithoutQuote,
            cameAfterOutside: fact.readOutside, shown: fact.factRev)
    }
}

/// Whether a memory page's control shows its working dot: only while its
/// act is on its way. Once no answer came the act is not over, but the lines
/// under the control say so and offer to try again, so the control rests.
public func memoryActIsOnItsWay(_ state: ActState?) -> Bool {
    switch state {
    case .sending, .confirming, .proving, .held: true
    default: false
    }
}
