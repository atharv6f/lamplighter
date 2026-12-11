// The read loader: a read sent when its screen opens, its four states, where
// its answer lives, an older answer that lands last, and the three cases a
// read is sent again by itself.

import Core
import Foundation
import Observation
import LinkRecords
import Ports
import TestKit
import Testing

private let run = RunChangesParams(run: RunId(rawValue: "r1"))

private func changesAnswer(_ id: Int, at place: Pos) -> [UInt8] {
    resultLine(id, RunChangesReturns(changes: [], atPos: place))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReadIsSentWhenItsScreenOpens() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    #expect(rig.loader.state(Calls.runChanges, run) == .notAsked)
    async let opened: Void = rig.loader.open(Calls.runChanges, run)
    let call = await sentCall(farEnd)
    #expect(call["method"] == .string("run.changes"))
    #expect(rig.loader.state(Calls.runChanges, run) == .loading)
    await farEnd.write(changesAnswer(callNumber(call), at: 7))
    await opened
    #expect(
        rig.loader.state(Calls.runChanges, run)
            == .loaded(RunChangesReturns(changes: [], atPos: 7)))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReadThatFillsTheStoreLeavesItsAnswerThere() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    let params = SessionGetParams(session: SessionId(rawValue: "s1"))
    async let opened: Void = rig.loader.open(Calls.sessionGet, params)
    let call = await sentCall(farEnd)
    await farEnd.write(
        resultLine(callNumber(call), SessionGetReturns(session: MadeUp.session("s1"), atPos: 4)))
    await opened
    #expect(rig.loader.state(Calls.sessionGet, params) == .loaded(InTheStore()))
    #expect(rig.store.sessions[SessionId(rawValue: "s1")] != nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aClosedScreensReadIsForgotten() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    async let first: Void = rig.loader.open(Calls.runChanges, run)
    let call = await sentCall(farEnd)
    await farEnd.write(changesAnswer(callNumber(call), at: 7))
    await first
    // A second screen that names the same read sends it again, and the read
    // is held until both have closed.
    async let second: Void = rig.loader.open(Calls.runChanges, run)
    let again = await sentCall(farEnd)
    await farEnd.write(changesAnswer(callNumber(again), at: 8))
    await second
    rig.loader.close(Calls.runChanges, run)
    #expect(rig.loader.state(Calls.runChanges, run) != .notAsked)
    rig.loader.close(Calls.runChanges, run)
    #expect(rig.loader.state(Calls.runChanges, run) == .notAsked)
}

@MainActor @Test(.timeLimit(.minutes(1))) func anOlderAnswerThatLandsLastIsDropped() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    async let opened: Void = rig.loader.open(Calls.runChanges, run)
    let first = await sentCall(farEnd)
    async let pressed: Void = rig.loader.tryAgain(Calls.runChanges, run)
    let second = await sentCall(farEnd)
    await farEnd.write(changesAnswer(callNumber(second), at: 9))
    await farEnd.write(changesAnswer(callNumber(first), at: 8))
    await opened
    await pressed
    #expect(
        rig.loader.state(Calls.runChanges, run)
            == .loaded(RunChangesReturns(changes: [], atPos: 9)))
}

@MainActor @Test(.timeLimit(.minutes(1))) func notReadyIsSentAgainOnceTheServiceServes() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    async let opened: Void = rig.loader.open(Calls.runChanges, run)
    let call = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(call), kind: "unavailable", reason: "not_ready"))
    await opened
    guard case .failed(.refused(let error)) = rig.loader.state(Calls.runChanges, run) else {
        Issue.record("not failed")
        return
    }
    #expect(error.reason == "not_ready")
    rig.store.applyRead(StatusGetReturns(status: MadeUp.status("starting"), revs: [:], atPos: 1))
    await rig.loader.statusChanged()
    #expect(await rig.nextIsOnlyARead(farEnd))
    rig.store.applyRead(StatusGetReturns(status: MadeUp.status("serving"), revs: [:], atPos: 2))
    async let serving: Void = rig.loader.statusChanged()
    let again = await sentCall(farEnd)
    #expect(again["method"] == .string("run.changes"))
    await farEnd.write(changesAnswer(callNumber(again), at: 3))
    await serving
    #expect(
        rig.loader.state(Calls.runChanges, run)
            == .loaded(RunChangesReturns(changes: [], atPos: 3)))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPassingRefusalIsSentAgainOnceAfterItsWait() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    async let opened: Void = rig.loader.open(Calls.runChanges, run)
    let call = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(callNumber(call), kind: "throttled", reason: "made_up", retryAfterMs: 2500))
    await rig.loaderWaits()
    rig.loaderClock.advance(by: 2.4)
    #expect(rig.loader.state(Calls.runChanges, run) == .loading)
    #expect(await rig.nextIsOnlyARead(farEnd))
    rig.loaderClock.advance(by: 0.1)
    let again = await sentCall(farEnd)
    #expect(again["method"] == .string("run.changes"))
    // A second passing refusal is shown: the read is sent again once only.
    await farEnd.write(refusalLine(callNumber(again), kind: "transient", reason: "made_up"))
    await opened
    guard case .failed(.refused(let error)) = rig.loader.state(Calls.runChanges, run) else {
        Issue.record("not failed")
        return
    }
    #expect(error.kind == .transient)
    #expect(rig.loaderClock.waitCount == 0)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPassingRefusalWithNoWaitWaitsOneSecond() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    async let opened: Void = rig.loader.open(Calls.runChanges, run)
    let call = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(call), kind: "timeout", reason: "made_up"))
    await rig.loaderWaits()
    rig.loaderClock.advance(by: 0.9)
    #expect(await rig.nextIsOnlyARead(farEnd))
    rig.loaderClock.advance(by: 0.1)
    let again = await sentCall(farEnd)
    await farEnd.write(changesAnswer(callNumber(again), at: 5))
    await opened
    #expect(
        rig.loader.state(Calls.runChanges, run)
            == .loaded(RunChangesReturns(changes: [], atPos: 5)))
}

@MainActor @Test(.timeLimit(.minutes(1))) func anyOtherRefusalWaitsForTryAgain() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    async let opened: Void = rig.loader.open(Calls.runChanges, run)
    let call = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(call), kind: "invalid_input", reason: "no_such"))
    await opened
    guard case .failed(.refused(let error)) = rig.loader.state(Calls.runChanges, run) else {
        Issue.record("not failed")
        return
    }
    #expect(error.reason == "no_such")
    #expect(rig.loaderClock.waitCount == 0)
    #expect(await rig.nextIsOnlyARead(farEnd))
    async let pressed: Void = rig.loader.tryAgain(Calls.runChanges, run)
    let again = await sentCall(farEnd)
    await farEnd.write(changesAnswer(callNumber(again), at: 6))
    await pressed
    #expect(
        rig.loader.state(Calls.runChanges, run)
            == .loaded(RunChangesReturns(changes: [], atPos: 6)))
}

@MainActor @Test(.timeLimit(.minutes(1))) func afterAReconnectTheOpenScreensReadsAreSentAgain()
    async
{
    let rig = LoaderRig()
    var farEnd = await rig.connect()
    let other = RunChangesParams(run: RunId(rawValue: "r2"))
    for params in [run, other] {
        async let opened: Void = rig.loader.open(Calls.runChanges, params)
        let call = await sentCall(farEnd)
        await farEnd.write(changesAnswer(callNumber(call), at: 1))
        await opened
    }
    rig.loader.close(Calls.runChanges, other)
    await farEnd.close()
    _ = await rig.client.waitForEnd()
    farEnd = await rig.connect()
    async let reconnected: Void = rig.loader.reconnected()
    let again = await sentCall(farEnd)
    #expect(again["params"] == .object(["run": .string("r1")]))
    await farEnd.write(changesAnswer(callNumber(again), at: 2))
    await reconnected
    #expect(await rig.nextIsOnlyARead(farEnd))
    #expect(
        rig.loader.state(Calls.runChanges, run)
            == .loaded(RunChangesReturns(changes: [], atPos: 2)))
}

@MainActor @Test(.timeLimit(.minutes(1))) func noAnswerIsShownAndALateAnswerStillLands() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    async let opened: Void = rig.loader.open(Calls.runChanges, run)
    let call = await sentCall(farEnd)
    while rig.linkClock.waitCount == 0, !Task.isCancelled {
        await Task.yield()
    }
    rig.linkClock.advance(by: 30)
    await opened
    #expect(rig.loader.state(Calls.runChanges, run) == .failed(.noAnswer))
    await farEnd.write(changesAnswer(callNumber(call), at: 4))
    #expect(await rig.nextIsOnlyARead(farEnd))
    #expect(
        rig.loader.state(Calls.runChanges, run)
            == .loaded(RunChangesReturns(changes: [], atPos: 4)))
}

@MainActor @Test(.timeLimit(.minutes(1))) func anAnswerThatDoesNotReadIsShownAsSuch() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    async let opened: Void = rig.loader.open(Calls.runChanges, run)
    let call = await sentCall(farEnd)
    await farEnd.write(
        Array(#"{"jsonrpc":"2.0","id":\#(callNumber(call)),"result":{"changes":7}}"#.utf8) + [10])
    await opened
    #expect(rig.loader.state(Calls.runChanges, run) == .failed(.notReadable))
}

@Test func everyReadTheStoreAppliesFillsTheStore() throws {
    let applied = try source(of: "Core/Store/ApplyRead.swift")
        .matches(of: /public func applyRead\(_ \w+: (\w+)Returns\)/).map { String($0.1) }
    let filling = try source(of: "Core/Reads/StoreFilling.swift")
        .matches(of: /extension (\w+)Returns: StoreFilling/).map { String($0.1) }
    let acts = Calls.all.filter { $0.kind == .act }.map(\.name)
    // A read whose answer the store applies must go there through the loader
    // too; an act's result is applied by the client.
    let reads = applied.filter { name in !acts.contains { typeName(of: $0) == name } }
    #expect(!reads.isEmpty)
    #expect(Set(reads) == Set(filling))
}

/// `key.took` gives `KeyTook`.
private func typeName(of call: String) -> String {
    call.split(whereSeparator: { $0 == "." || $0 == "_" }).map {
        $0.prefix(1).uppercased() + $0.dropFirst()
    }
    .joined()
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReadOnItsWayIsNotSentTwice() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    async let first: Void = rig.loader.open(Calls.runChanges, run)
    let call = await sentCall(farEnd)
    await rig.loader.open(Calls.runChanges, run)
    #expect(await rig.nextIsOnlyARead(farEnd))
    await farEnd.write(changesAnswer(callNumber(call), at: 7))
    await first
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReadClosedDuringItsWaitIsNotSentAgain() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    async let opened: Void = rig.loader.open(Calls.runChanges, run)
    let call = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(call), kind: "transient", reason: "made_up"))
    await rig.loaderWaits()
    rig.loader.close(Calls.runChanges, run)
    rig.loaderClock.advance(by: 1)
    await opened
    #expect(await rig.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aScreenReadingAStateIsToldWhenItChanges() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    async let opened: Void = rig.loader.open(Calls.runChanges, run)
    let call = await sentCall(farEnd)
    let told = Told()
    withObservationTracking {
        _ = rig.loader.state(Calls.runChanges, run)
    } onChange: {
        told.mark()
    }
    await farEnd.write(changesAnswer(callNumber(call), at: 7))
    await opened
    #expect(told.happened)
}

/// Whether an observed value changed.
private final class Told: @unchecked Sendable {
    private let lock = NSLock()
    private var marked = false
    var happened: Bool { lock.withLock { marked } }
    func mark() { lock.withLock { marked = true } }
}
