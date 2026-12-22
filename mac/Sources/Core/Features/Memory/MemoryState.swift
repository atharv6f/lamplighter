// The memory page: the facts Lamplighter keeps, a card for each fact that
// waits for the owner's OK, the search field, and the line that leads to
// the memory test. Its state is built from the reads it named; the builder
// keeps nothing.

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
    /// Whether the search field is drawn: only when the service offers the
    /// search.
    public let searches: Bool
    /// What a search found, while the owner has searched.
    public let found: MemoryFound?
    /// The line that leads to the memory test, or nil when the service does
    /// not offer the test.
    public let test: AppWords?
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
    /// The facts, and what is under them.
    case rows([MemoryRow], under: MemoryListFoot)
}

/// One fact of the list.
public struct MemoryRow: Sendable, Equatable, Identifiable {
    /// The fact.
    public let id: MemoryId
    /// The fact's words.
    public let text: MarkedText
    /// Who said it and when, or that it waits for another look.
    public let detail: AppWords
}

/// What is under the list.
public enum MemoryListFoot: Sendable, Equatable {
    /// Every fact is shown.
    case nothing
    /// Only the first facts are shown, and the control shows them all.
    case showAll(AppWords)
    /// Every fact read so far is shown, and how reading more stands.
    case more(MorePages)
}

/// What a search found.
public enum MemoryFound: Sendable, Equatable {
    /// The search was sent and nothing has come back.
    case searching
    /// The search failed.
    case failed(ReadFailure)
    /// The facts that hold the words, best first. Empty when none does.
    case facts([MemoryHit])
}

/// One fact a search found.
public struct MemoryHit: Sendable, Equatable, Identifiable {
    /// The fact.
    public let id: MemoryId
    /// The words in their surroundings.
    public let line: MarkedText
}

/// How many facts the list shows before "Show all", as the canvas draws it.
public let memoryFirstRows = 5

/// The reads the memory page names, as the builder takes them.
public struct MemoryReads: Sendable {
    /// The facts, held ones first.
    public let list: ReadState<PagedList<MemoryListReturns>>
    /// The last memory test, when the service offers the test.
    public let testLast: ReadState<MemoryTestLastReturns>
    /// The search the owner made, when there is one.
    public let search: ReadState<SearchFindReturns>?

    /// Gathers the reads.
    public init(
        list: ReadState<PagedList<MemoryListReturns>>,
        testLast: ReadState<MemoryTestLastReturns>,
        search: ReadState<SearchFindReturns>?
    ) {
        self.list = list
        self.testLast = testLast
        self.search = search
    }
}

/// Builds the memory page's state.
///
/// `showsAll` says whether the owner pressed "Show all". `offered` is what
/// the service's hello listed.
public func memoryState(
    _ reads: MemoryReads, showsAll: Bool, offered: Set<String>, now: Date, zone: DrawingZone
) -> MemoryState {
    let pages = loadedPages(reads.list)
    let facts = pages.flatMap(\.facts)
    let lookAgain = Set(pages.flatMap(\.lookAgain))
    let held = facts.filter { $0.status == .quarantined }
    return MemoryState(
        held: held.map { heldCard($0, now: now, zone: zone) },
        list: memoryList(
            reads.list, facts.filter { $0.status != .quarantined }, lookAgain: lookAgain,
            showsAll: showsAll, zone: zone),
        unreadable: pages.flatMap(\.unreadable).map { RecordText($0) },
        searches: offered.contains("manage_sessions"),
        found: reads.search.map(memoryFound),
        test: offered.contains("memory_test") ? memoryTestLine(reads.testLast) : nil)
}

private func loadedPages(_ list: ReadState<PagedList<MemoryListReturns>>) -> [MemoryListReturns] {
    guard case .loaded(let held) = list else { return [] }
    return held.pages
}

private func memoryList(
    _ read: ReadState<PagedList<MemoryListReturns>>, _ facts: [Fact], lookAgain: Set<MemoryId>,
    showsAll: Bool, zone: DrawingZone
) -> MemoryList {
    switch read {
    case .notAsked, .loading:
        return .loading
    case .failed(let failure):
        return .failed(failure)
    case .loaded(let held):
        let rows = facts.map { memoryRow($0, looksAgain: lookAgain.contains($0.id), zone: zone) }
        guard showsAll || (rows.count <= memoryFirstRows && held.more == .end) else {
            // A count only once every fact is held: with more pages to read
            // the number would be too small.
            let showAll: AppWords = held.more == .end ? "Show all \(rows.count)" : "Show all"
            return .rows(Array(rows.prefix(memoryFirstRows)), under: .showAll(showAll))
        }
        return .rows(rows, under: held.more == .end ? .nothing : .more(held.more))
    }
}

private func memoryRow(_ fact: Fact, looksAgain: Bool, zone: DrawingZone) -> MemoryRow {
    let detail: AppWords
    if looksAgain {
        detail =
            "Not confirmed since \(MemoryDays.day(fact.confirmedAt.date, in: zone)). Open it to say whether it still holds."
    } else {
        let day = MemoryDays.day(fact.createdAt.date, in: zone)
        let said: AppWords =
            fact.saidBy == "you" ? "You said so on \(day)" : "Lamplighter put it forward on \(day)"
        detail = fact.private ? said + ", in a private chat" : said
    }
    return MemoryRow(id: fact.id, text: fact.text, detail: detail)
}

private func heldCard(_ fact: Fact, now: Date, zone: DrawingZone) -> MemoryHeldCard {
    let when = MemoryDays.onNear(fact.createdAt.date, now: now, in: zone)
    // The service holds a fact for one of two reasons, and knows neither
    // way that the owner did not say it: only that outside text came first,
    // or that no quote of their words was found.
    let line: AppWords =
        fact.readOutside
        ? "It came after outside text Lamplighter read \(when), so it may come from that text and not from you. Keep it only if you know it is true. It is not used until you decide."
        : "Lamplighter put it forward \(when) without quoting your words, so it cannot tell whether you said it. Keep it if it is true. It is not used until you decide."
    return MemoryHeldCard(id: fact.id, text: fact.text, line: line, shown: fact.factRev)
}

private func memoryFound(_ read: ReadState<SearchFindReturns>) -> MemoryFound {
    switch read {
    case .notAsked, .loading:
        return .searching
    case .failed(let failure):
        return .failed(failure)
    case .loaded(let answer):
        // The search covers chats, jobs and skills too; this page keeps the
        // facts.
        return .facts(
            answer.hits.filter { $0.what == "fact" }.map {
                MemoryHit(id: MemoryId(rawValue: $0.id), line: $0.line)
            })
    }
}

/// The line under "Does memory help?": the canvas's, with the last test's
/// counts when they were kept.
private func memoryTestLine(_ read: ReadState<MemoryTestLastReturns>) -> AppWords {
    guard case .loaded(let answer) = read else {
        return "A test on questions about your own facts."
    }
    guard let last = answer.last else {
        return "A test on questions about your own facts. It has not run yet."
    }
    // The service keeps the counts only for questions from the owner's own
    // facts; a run on made-up questions has nothing to say about them.
    guard last.fromOwnFacts else {
        return "A test on questions about your own facts. The last run used made-up questions."
    }
    return
        "A test on \(last.questions) questions about your own facts. Last time: \(last.rightWith) right with memory, \(last.rightWithout) without."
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
