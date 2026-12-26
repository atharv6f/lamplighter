// The memory test's page: the newest result wins, whether it came from the
// last result read or from a run's own result, a run shows its progress
// with "Stop", and a run that did not finish is told only when it came
// after the counts shown.

import Foundation
import LinkRecords
import Testing

@testable import Core

private func state(
    last: ReadState<MemoryTestLastReturns>, runs: [(String, String, MemoryTestResult?)] = [],
    today: DayUse? = nil
) -> MemoryTestState {
    memoryTestState(
        last: last, operations: memoryTestRuns(runs), today: today, now: memoryNow,
        zone: memoryZone)
}

private func last(_ result: MemoryTestResult?) -> ReadState<MemoryTestLastReturns> {
    .loaded(MemoryTestLastReturns(last: result, atPos: 3))
}

@Test func theLastRunsCountsAreTheCanvasLines() {
    let page = state(last: last(memoryResult()))
    #expect(
        page.last
            == .counts(
                heading: "Last run, Sunday", withMemory: "26 of 30 right",
                withoutMemory: "9 of 30 right"))
    #expect(
        page.lead
            == "30 questions with known answers about your own facts, asked once with memory on and once with it off."
    )
    #expect(page.run == "Run it again")
    #expect(page.running == nil)
    #expect(page.unfinished == nil)
}

@Test func aRunThatEndedAfterTheLastReadGivesTheNewestCounts() {
    let newer = memoryResult(right: 28, without: 10, ran: memoryDaysAgo(1))
    let page = state(last: last(memoryResult()), runs: [("op-1", "done", newer)])
    #expect(
        page.last
            == .counts(
                heading: "Last run, yesterday", withMemory: "28 of 30 right",
                withoutMemory: "10 of 30 right"))
}

@Test func anOlderRunsResultDoesNotHideANewerOneRead() {
    let older = memoryResult(right: 20, ran: memoryDaysAgo(9))
    let page = state(last: last(memoryResult()), runs: [("op-1", "done", older)])
    #expect(
        page.last
            == .counts(
                heading: "Last run, Sunday", withMemory: "26 of 30 right",
                withoutMemory: "9 of 30 right"))
}

@Test func aRunningTestShowsItsProgressAndTheWorkStopNames() {
    let page = state(last: last(nil), runs: [("op-1", "running", nil)])
    #expect(page.running?.operation == OperationId(rawValue: "op-1"))
    #expect(page.running?.part == 0.2)
    #expect(page.last == MemoryTestLast.none)
    #expect(page.run == "Run it")
}

@Test func aRunThatFailedAfterTheCountsShownSaysSo() {
    // The read result ran six days ago; this run started ten days ago and
    // then one day later, so the second one is newer than nothing read.
    let page = state(last: last(nil), runs: [("op-1", "failed", nil)])
    #expect(page.unfinished?.words == "The last run did not finish.")
    #expect(page.unfinished?.message?.text == "The model on this Mac stopped.")
    let stopped = state(last: last(nil), runs: [("op-1", "cancelled", nil)])
    #expect(
        stopped.unfinished == MemoryTestUnfinished(words: "The last run was stopped.", message: nil)
    )
}

@Test func aFailureOlderThanTheCountsShownIsNotTold() {
    // The run started ten days ago; the counts shown are from six days ago.
    let page = state(last: last(memoryResult()), runs: [("op-1", "failed", nil)])
    #expect(page.unfinished == nil)
}

@Test func theMadeUpQuestionsGiveNoCounts() {
    let page = state(last: last(memoryResult(ownFacts: false)))
    #expect(page.last == .madeUp(heading: "Last run, Sunday"))
}

@Test func anotherCallsWorkIsNotTheTest() {
    var runs = memoryTestRuns([("op-1", "running", nil)])
    let other = LinkOperation(
        id: OperationId(rawValue: "op-2"), startedBy: "model.download", state: .running,
        startedAt: memoryDaysAgo(0))
    runs[other.id] = other
    let page = memoryTestState(
        last: last(nil), operations: runs, today: nil, now: memoryNow, zone: memoryZone)
    #expect(page.running?.operation == OperationId(rawValue: "op-1"))
}

@Test func theCostIsSaidBeforeTheControl() {
    let today = DayUse(
        day: Day(rawValue: "2026-12-09"), resetsAt: memoryDaysAgo(0), spent: 400_000,
        cap: 5_000_000, unpricedCalls: 0, runs: 14, capRuns: 400)
    #expect(
        state(last: last(memoryResult()), today: today).cost.text
            == "A run asks the model 60 questions, and counts toward your limit for a day: "
            + "$0.40 of $5.00 is spent.")
    // With no limit there is none to near.
    let unlimited = DayUse(
        day: today.day, resetsAt: today.resetsAt, spent: 400_000, unpricedCalls: 0, runs: 14)
    #expect(
        state(last: last(memoryResult()), today: unlimited).cost
            == "A run asks the model 60 questions.")
    // Before any run the count is not known.
    #expect(state(last: last(nil)).cost == "A run asks the model each question twice.")
}
