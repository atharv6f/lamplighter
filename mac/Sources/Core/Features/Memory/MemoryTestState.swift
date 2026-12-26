// The memory test's page: the last run's counts with memory on and off, the
// test running now as long work with its progress and "Stop", and how the
// last run ended when it did not finish. The newest result wins, whether it
// came from `memory.test_last` or from the ended work's own result.

import Foundation
import LinkRecords
import Words

/// What the memory test's page shows.
public struct MemoryTestState: Sendable, Equatable {
    /// The line under the title.
    public let lead: AppWords
    /// The last result, or why there is none.
    public let last: MemoryTestLast
    /// The test running now, when one is.
    public let running: MemoryTestRunning?
    /// How the newest run ended, when it did not finish and came after the
    /// last result.
    public let unfinished: MemoryTestUnfinished?
    /// The words of the control that runs the test.
    public let run: AppWords
    /// Before the control: how many model questions a run asks, and what
    /// is left of the day's limit where there is one.
    public let cost: AppWords
}

/// The last result, as the page shows it.
public enum MemoryTestLast: Sendable, Equatable {
    /// The last result has not come.
    case loading
    /// It could not be read.
    case failed(ReadFailure)
    /// No test has run.
    case none
    /// The last run was on made-up questions, so it gave no counts about
    /// the owner's own facts.
    case madeUp(heading: AppWords)
    /// The counts.
    case counts(heading: AppWords, withMemory: AppWords, withoutMemory: AppWords)
}

/// The test running now.
public struct MemoryTestRunning: Sendable, Equatable {
    /// The work, which "Stop" names.
    public let operation: OperationId
    /// How much is done, from 0 to 1, when the work counts its parts.
    public let part: Double?
    /// What it is doing now, in the service's words.
    public let line: MarkedText?
}

/// A run that did not finish.
public struct MemoryTestUnfinished: Sendable, Equatable {
    /// The app's words for how it ended.
    public let words: AppWords
    /// The service's words for why, when it failed.
    public let message: MarkedText?
}

/// Builds the memory test's page from `memory.test_last` and the store's
/// long work.
public func memoryTestState(
    last read: ReadState<MemoryTestLastReturns>, operations: [OperationId: LinkOperation],
    today: DayUse?, now: Date, zone: DrawingZone
) -> MemoryTestState {
    let tests = operations.values.filter { $0.startedBy == Calls.memoryTest.row.name }
    let newestRun = tests.max { ($0.startedAt, $0.id.rawValue) < ($1.startedAt, $1.id.rawValue) }
    let result = newestResult(read, tests)
    let last = memoryTestLast(read, result, now: now, zone: zone)
    let questions: AppWords = result.map { "\($0.questions) questions" } ?? "Questions"
    return MemoryTestState(
        lead:
            "\(questions) with known answers about your own facts, asked once with memory on and once with it off.",
        last: last,
        running: newestRun.flatMap(running),
        unfinished: newestRun.flatMap { unfinished($0, after: result) },
        run: result == nil ? "Run it" : "Run it again",
        cost: testCost(questions: result?.questions, today: today))
}

/// What a run asks of the model, said before the press. A run asks each
/// question twice, with memory on and off. The app cannot price it, since
/// the model and its price are the service's, so it says how near the day's
/// limit is instead, where there is one.
private func testCost(questions: Int?, today: DayUse?) -> AppWords {
    let asks: AppWords =
        questions.map { "A run asks the model \(countWords($0 * 2)) questions" }
        ?? "A run asks the model each question twice"
    guard let today, let limit = today.cap else { return asks + "." }
    return asks + ", and counts toward your limit for a day: " + moneyWords(today.spent) + " of "
        + moneyWords(limit) + " is spent."
}

/// The newest of the last result read and the results of ended runs.
private func newestResult(_ read: ReadState<MemoryTestLastReturns>, _ tests: [LinkOperation])
    -> MemoryTestResult?
{
    var results = tests.compactMap(resultOf)
    if case .loaded(let answer) = read, let last = answer.last {
        results.append(last)
    }
    return results.max { $0.ranAt < $1.ranAt }
}

/// The result an ended run carries, in the shape `memory.test` names.
private func resultOf(_ operation: LinkOperation) -> MemoryTestResult? {
    guard operation.state == .done, let result = operation.result,
        let data = try? JSONEncoder().encode(result)
    else { return nil }
    return try? JSONDecoder().decode(MemoryTestResult.self, from: data)
}

private func memoryTestLast(
    _ read: ReadState<MemoryTestLastReturns>, _ result: MemoryTestResult?, now: Date,
    zone: DrawingZone
) -> MemoryTestLast {
    if let result {
        let heading: AppWords =
            "Last run, \(MemoryDays.near(result.ranAt.date, now: now, in: zone))"
        guard result.fromOwnFacts else { return .madeUp(heading: heading) }
        return .counts(
            heading: heading,
            withMemory: "\(result.rightWith) of \(result.questions) right",
            withoutMemory: "\(result.rightWithout) of \(result.questions) right")
    }
    switch read {
    case .notAsked, .loading: return .loading
    case .failed(let failure): return .failed(failure)
    case .loaded: return .none
    }
}

private func running(_ operation: LinkOperation) -> MemoryTestRunning? {
    guard operation.state == .running else { return nil }
    var part: Double?
    if let done = operation.done, let of = operation.of, of > 0 {
        part = min(1, max(0, Double(done) / Double(of)))
    }
    return MemoryTestRunning(operation: operation.id, part: part, line: operation.line)
}

/// How the newest run ended, when it ended without a result and after the
/// last result shown: an older failure says nothing about the counts shown.
private func unfinished(_ operation: LinkOperation, after result: MemoryTestResult?)
    -> MemoryTestUnfinished?
{
    if let result, operation.startedAt <= result.ranAt { return nil }
    switch operation.state {
    case .failed:
        return MemoryTestUnfinished(
            words: "The last run did not finish.", message: operation.failure?.message)
    case .cancelled:
        return MemoryTestUnfinished(words: "The last run was stopped.", message: nil)
    default:
        return nil
    }
}
