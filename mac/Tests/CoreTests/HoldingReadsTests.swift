// A read held for as long as the task that asked for it runs, as a view's
// task holds the reads its view draws from.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private let run = RunChangesParams(run: RunId(rawValue: "r1"))

@MainActor @Test(.timeLimit(.minutes(1))) func aReadIsHeldUntilItsTaskIsCancelled() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    let holding = Task { await rig.loader.holdUntilCancelled(Calls.runChanges, run) }
    let call = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(call), RunChangesReturns(changes: [], atPos: 7)))
    let loaded: ReadState<RunChangesReturns> = .loaded(RunChangesReturns(changes: [], atPos: 7))
    while rig.loader.state(Calls.runChanges, run) != loaded {
        await Task.yield()
    }
    // Still held while its task runs.
    for _ in 0..<100 { await Task.yield() }
    #expect(rig.loader.state(Calls.runChanges, run) == loaded)
    holding.cancel()
    await holding.value
    #expect(rig.loader.state(Calls.runChanges, run) == .notAsked)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aListIsHeldUntilItsTaskIsCancelled() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    let params = QuestionHistoryParams(job: JobId(rawValue: "j1"))
    let page = QuestionHistoryReturns(questions: [], atPos: 3)
    let holding = Task { await rig.loader.holdListUntilCancelled(Calls.questionHistory, params) }
    let call = await sentCall(farEnd)
    #expect(call["method"] == .string("question.history"))
    await farEnd.write(resultLine(callNumber(call), page))
    let loaded: ReadState<PagedList<QuestionHistoryReturns>> = .loaded(
        PagedList(pages: [page], more: .end))
    while rig.loader.list(Calls.questionHistory, params) != loaded {
        await Task.yield()
    }
    for _ in 0..<100 { await Task.yield() }
    #expect(rig.loader.list(Calls.questionHistory, params) == loaded)
    holding.cancel()
    await holding.value
    #expect(rig.loader.list(Calls.questionHistory, params) == .notAsked)
}

@MainActor @Test(.timeLimit(.minutes(1))) func eachReadIsHeldUntilTheirTaskIsCancelled() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    let other = RunChangesParams(run: RunId(rawValue: "r2"))
    let holding = Task { await rig.loader.holdEachUntilCancelled(Calls.runChanges, [run, other]) }
    for _ in 0..<2 {
        let call = await sentCall(farEnd)
        await farEnd.write(resultLine(callNumber(call), RunChangesReturns(changes: [], atPos: 7)))
    }
    let loaded: ReadState<RunChangesReturns> = .loaded(RunChangesReturns(changes: [], atPos: 7))
    while rig.loader.state(Calls.runChanges, other) != loaded {
        await Task.yield()
    }
    for _ in 0..<100 { await Task.yield() }
    #expect(rig.loader.state(Calls.runChanges, run) == loaded)
    #expect(rig.loader.state(Calls.runChanges, other) == loaded)
    holding.cancel()
    await holding.value
    #expect(rig.loader.state(Calls.runChanges, run) == .notAsked)
    #expect(rig.loader.state(Calls.runChanges, other) == .notAsked)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aHeldReadIsSentAgainUntilItsTaskIsCancelled() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    let holding = Task { await rig.loader.holdUntilCancelled(Calls.runChanges, run) }
    let first = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(first), RunChangesReturns(changes: [], atPos: 7)))
    let loaded: ReadState<RunChangesReturns> = .loaded(RunChangesReturns(changes: [], atPos: 7))
    while rig.loader.state(Calls.runChanges, run) != loaded {
        await Task.yield()
    }
    let again = Task {
        await rig.loader.sendAgainUntilCancelled(Calls.runChanges, run, every: 5)
    }
    await rig.loaderWaits()
    rig.loaderClock.advance(by: 5)
    let second = await sentCall(farEnd)
    #expect(second["method"] == .string("run.changes"))
    await farEnd.write(resultLine(callNumber(second), RunChangesReturns(changes: [], atPos: 9)))
    again.cancel()
    await again.value
    holding.cancel()
    await holding.value
}
