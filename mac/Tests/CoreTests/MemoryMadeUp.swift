// Made-up facts and answers for the memory pages' tests. Every word is
// invented.

import Foundation
import LinkRecords

@testable import Core

/// A moment the tests call now: Saturday 12 December 2026, 14:15 UTC.
let memoryNow = Date(timeIntervalSince1970: 1_797_084_900)

/// The owner's zone in the tests.
let memoryZone = DrawingZone(ownerZone: "Europe/Lisbon", orThisMacs: "UTC")

/// A moment some whole days before now.
func memoryDaysAgo(_ days: Double) -> Time {
    Time(memoryNow.addingTimeInterval(-days * 86_400))
}

/// A text the owner wrote.
func memoryWords(_ text: String, source: TextSource = .you) -> MarkedText {
    MarkedText(text: text, source: source, unseen: [], cut: false)
}

/// A made-up fact, in use unless a status is given.
func memoryFact(
    _ id: String, _ text: String = "Prefers early flights.", status: MemoryStatus = .active,
    saidBy: String = "you", readOutside: Bool = false, isPrivate: Bool = false,
    session: String? = nil, quote: String? = nil, made: Time = memoryDaysAgo(39),
    confirmed: Time = memoryDaysAgo(39), rev: String = "rev-1", reason: MarkedText? = nil
) -> Fact {
    Fact(
        id: MemoryId(rawValue: id), memoryType: .user, status: status, text: memoryWords(text),
        saidBy: saidBy, readOutside: readOutside, private: isPrivate,
        session: session.map { SessionId(rawValue: $0) }, quote: quote.map { memoryWords($0) },
        createdAt: made, confirmedAt: confirmed, reason: reason, factRev: Rev(rawValue: rev))
}

/// One page of facts, the last unless a next page is named.
func memoryPage(
    _ facts: [Fact], lookAgain: [String] = [], lookedUp: [FactLookUp] = [], next: String? = nil,
    unreadable: [String] = []
) -> MemoryListReturns {
    MemoryListReturns(
        facts: facts, lookAgain: lookAgain.map { MemoryId(rawValue: $0) }, lookedUp: lookedUp,
        unreadable: unreadable, next: next.map { Cursor(rawValue: $0) },
        rev: Rev(rawValue: "memory-1"), atPos: 3)
}

/// The list read as these pages, with more to read when the last has a
/// next page.
func memoryListRead(_ pages: [MemoryListReturns]) -> ReadState<PagedList<MemoryListReturns>> {
    .loaded(PagedList(pages: pages, more: pages.last?.next == nil ? .end : .ready))
}

/// The memory page's reads, with no test and no search unless given.
func memoryReads(
    _ list: ReadState<PagedList<MemoryListReturns>>,
    testLast: ReadState<MemoryTestLastReturns> = .loading,
    search: ReadState<SearchFindReturns>? = nil
) -> MemoryReads {
    MemoryReads(list: list, testLast: testLast, search: search)
}

/// A made-up test result.
func memoryResult(
    right: Int = 26, without: Int = 9, of questions: Int = 30, ownFacts: Bool = true,
    ran: Time = memoryDaysAgo(6)
) -> MemoryTestResult {
    MemoryTestResult(
        questions: questions, rightWith: right, rightWithout: without, fromOwnFacts: ownFacts,
        model: "made-up-model", ranAt: ran)
}

/// Runs of the memory test as the store holds them: each an id, a state,
/// and the result a finished run carries. Each starts a day after the one
/// before it, the first ten days ago.
func memoryTestRuns(_ runs: [(String, String, MemoryTestResult?)]) -> [OperationId: LinkOperation] {
    var operations: [OperationId: LinkOperation] = [:]
    for (number, (id, state, result)) in runs.enumerated() {
        let operation = LinkOperation(
            id: OperationId(rawValue: id), startedBy: "memory.test",
            state: OperationState(rawValue: state), startedAt: memoryDaysAgo(Double(10 - number)),
            done: state == "running" ? 12 : nil, of: state == "running" ? 60 : nil,
            failure: state == "failed"
                ? ErrorData(
                    kind: .unavailable, effect: .none, reason: "local_model_down",
                    message: memoryWords("The model on this Mac stopped.", source: .harness))
                : nil,
            result: result.map(memoryJson))
        operations[operation.id] = operation
    }
    return operations
}

/// A record as the JSON an operation's result holds.
func memoryJson(_ value: some Encodable) -> Json {
    let data = (try? JSONEncoder().encode(value)) ?? Data()
    return (try? JSONDecoder().decode(Json.self, from: data)) ?? .null
}

/// The params of a line the far end read.
func memoryParams(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}
