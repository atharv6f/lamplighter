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

private let socket = "/made-up/service.sock"
private let run = RunChangesParams(run: RunId(rawValue: "r1"))

private func json(_ value: some Encodable) -> String {
    String(decoding: (try? JSONEncoder().encode(value)) ?? Data(), as: UTF8.self)
}

private func answer(_ id: Int, _ result: some Encodable) -> [UInt8] {
    Array(#"{"jsonrpc":"2.0","id":\#(id),"result":\#(json(result))}"#.utf8) + [10]
}

private func refusal(_ id: Int, kind: String, reason: String, retryAfterMs: Int? = nil)
    -> [UInt8]
{
    let wait = retryAfterMs.map { #","retry_after_ms":\#($0)"# } ?? ""
    return Array(
        #"{"jsonrpc":"2.0","id":\#(id),"error":{"code":-32000,"message":"m","data":{"kind":"\#(kind)","effect":"none","reason":"\#(reason)","message":{"text":"made-up","source":"harness","unseen":[],"cut":false}\#(wait)}}}"#
            .utf8) + [10]
}

private func changesAnswer(_ id: Int, at place: Pos) -> [UInt8] {
    answer(id, RunChangesReturns(changes: [], atPos: place))
}

/// A line the client sent, read as an object.
private func sent(_ farEnd: PipeFarEnd) async -> [String: Json] {
    guard let line = await farEnd.readLine(),
        let object = try? JSONDecoder().decode([String: Json].self, from: Data(line))
    else { return [:] }
    return object
}

private func id(_ line: [String: Json]) -> Int {
    if case .int(let id) = line["id"] { return id }
    return -1
}

@MainActor private final class LoaderRig {
    let store = Store()
    let transport = PipeTransport(listeningOn: [socket])
    let linkClock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    /// The loader's own clock, so its waits are counted apart from the
    /// client's.
    let loaderClock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let client: LinkClient
    let loader: ReadLoader

    init() {
        client = LinkClient(
            store: store, transport: transport, clock: linkClock, log: LogList(),
            role: LinkRole(rawValue: "service"), appVersion: "0.0.1")
        loader = ReadLoader(client: client, store: store, clock: loaderClock)
    }

    /// Connects to a service with no stream, and gives its far end.
    func connect() async -> PipeFarEnd {
        async let connecting = client.connect(path: socket)
        let farEnd = await transport.nextFarEnd()
        let hello = await sent(farEnd)
        await farEnd.write(
            answer(
                id(hello),
                LinkHelloReturns(
                    protocol: 1, minor: 0, role: LinkRole(rawValue: "service"),
                    capabilities: ["link", "sessions", "run_record"],
                    limits: LinkLimits(frameBytes: 1_048_576, page: 200, textChars: 16_000),
                    owner: OwnerFacts(phonePaired: false), proofs: [], codeRevision: "made-up")))
        _ = await connecting
        return farEnd
    }

    /// Waits until the loader is waiting on its clock.
    func loaderWaits() async {
        // A time limit cancels the test, and a loop that never asks would
        // hold it for ever.
        while loaderClock.waitCount == 0, !Task.isCancelled {
            await Task.yield()
        }
    }
}

/// Makes a read and says whether the next line the client sends is that
/// read, so no line was sent before it.
@MainActor private func nextIsOnlyARead(_ rig: LoaderRig, _ farEnd: PipeFarEnd) async -> Bool {
    async let read = rig.client.read(
        Calls.sessionGet, SessionGetParams(session: SessionId(rawValue: "x"))
    ) { _ in }
    let call = await sent(farEnd)
    await farEnd.write(answer(id(call), SessionGetReturns(session: MadeUp.session("x"), atPos: 1)))
    _ = await read
    return call["method"] == .string("session.get")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReadIsSentWhenItsScreenOpens() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    #expect(rig.loader.state(Calls.runChanges, run) == .notAsked)
    async let opened: Void = rig.loader.open(Calls.runChanges, run)
    let call = await sent(farEnd)
    #expect(call["method"] == .string("run.changes"))
    #expect(rig.loader.state(Calls.runChanges, run) == .loading)
    await farEnd.write(changesAnswer(id(call), at: 7))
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
    let call = await sent(farEnd)
    await farEnd.write(answer(id(call), SessionGetReturns(session: MadeUp.session("s1"), atPos: 4)))
    await opened
    #expect(rig.loader.state(Calls.sessionGet, params) == .loaded(InTheStore()))
    #expect(rig.store.sessions[SessionId(rawValue: "s1")] != nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aClosedScreensReadIsForgotten() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    async let first: Void = rig.loader.open(Calls.runChanges, run)
    let call = await sent(farEnd)
    await farEnd.write(changesAnswer(id(call), at: 7))
    await first
    // A second screen that names the same read sends it again, and the read
    // is held until both have closed.
    async let second: Void = rig.loader.open(Calls.runChanges, run)
    let again = await sent(farEnd)
    await farEnd.write(changesAnswer(id(again), at: 8))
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
    let first = await sent(farEnd)
    async let pressed: Void = rig.loader.tryAgain(Calls.runChanges, run)
    let second = await sent(farEnd)
    await farEnd.write(changesAnswer(id(second), at: 9))
    await farEnd.write(changesAnswer(id(first), at: 8))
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
    let call = await sent(farEnd)
    await farEnd.write(refusal(id(call), kind: "unavailable", reason: "not_ready"))
    await opened
    guard case .failed(.refused(let error)) = rig.loader.state(Calls.runChanges, run) else {
        Issue.record("not failed")
        return
    }
    #expect(error.reason == "not_ready")
    rig.store.applyRead(StatusGetReturns(status: MadeUp.status("starting"), revs: [:], atPos: 1))
    await rig.loader.statusChanged()
    #expect(await nextIsOnlyARead(rig, farEnd))
    rig.store.applyRead(StatusGetReturns(status: MadeUp.status("serving"), revs: [:], atPos: 2))
    async let serving: Void = rig.loader.statusChanged()
    let again = await sent(farEnd)
    #expect(again["method"] == .string("run.changes"))
    await farEnd.write(changesAnswer(id(again), at: 3))
    await serving
    #expect(
        rig.loader.state(Calls.runChanges, run)
            == .loaded(RunChangesReturns(changes: [], atPos: 3)))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPassingRefusalIsSentAgainOnceAfterItsWait() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    async let opened: Void = rig.loader.open(Calls.runChanges, run)
    let call = await sent(farEnd)
    await farEnd.write(refusal(id(call), kind: "throttled", reason: "made_up", retryAfterMs: 2500))
    await rig.loaderWaits()
    rig.loaderClock.advance(by: 2.4)
    #expect(rig.loader.state(Calls.runChanges, run) == .loading)
    #expect(await nextIsOnlyARead(rig, farEnd))
    rig.loaderClock.advance(by: 0.1)
    let again = await sent(farEnd)
    #expect(again["method"] == .string("run.changes"))
    // A second passing refusal is shown: the read is sent again once only.
    await farEnd.write(refusal(id(again), kind: "transient", reason: "made_up"))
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
    let call = await sent(farEnd)
    await farEnd.write(refusal(id(call), kind: "timeout", reason: "made_up"))
    await rig.loaderWaits()
    rig.loaderClock.advance(by: 0.9)
    #expect(await nextIsOnlyARead(rig, farEnd))
    rig.loaderClock.advance(by: 0.1)
    let again = await sent(farEnd)
    await farEnd.write(changesAnswer(id(again), at: 5))
    await opened
    #expect(
        rig.loader.state(Calls.runChanges, run)
            == .loaded(RunChangesReturns(changes: [], atPos: 5)))
}

@MainActor @Test(.timeLimit(.minutes(1))) func anyOtherRefusalWaitsForTryAgain() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    async let opened: Void = rig.loader.open(Calls.runChanges, run)
    let call = await sent(farEnd)
    await farEnd.write(refusal(id(call), kind: "invalid_input", reason: "no_such"))
    await opened
    guard case .failed(.refused(let error)) = rig.loader.state(Calls.runChanges, run) else {
        Issue.record("not failed")
        return
    }
    #expect(error.reason == "no_such")
    #expect(rig.loaderClock.waitCount == 0)
    #expect(await nextIsOnlyARead(rig, farEnd))
    async let pressed: Void = rig.loader.tryAgain(Calls.runChanges, run)
    let again = await sent(farEnd)
    await farEnd.write(changesAnswer(id(again), at: 6))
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
        let call = await sent(farEnd)
        await farEnd.write(changesAnswer(id(call), at: 1))
        await opened
    }
    rig.loader.close(Calls.runChanges, other)
    await farEnd.close()
    _ = await rig.client.waitForEnd()
    farEnd = await rig.connect()
    async let reconnected: Void = rig.loader.reconnected()
    let again = await sent(farEnd)
    #expect(again["params"] == .object(["run": .string("r1")]))
    await farEnd.write(changesAnswer(id(again), at: 2))
    await reconnected
    #expect(await nextIsOnlyARead(rig, farEnd))
    #expect(
        rig.loader.state(Calls.runChanges, run)
            == .loaded(RunChangesReturns(changes: [], atPos: 2)))
}

@MainActor @Test(.timeLimit(.minutes(1))) func noAnswerIsShownAndALateAnswerStillLands() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    async let opened: Void = rig.loader.open(Calls.runChanges, run)
    let call = await sent(farEnd)
    while rig.linkClock.waitCount == 0, !Task.isCancelled {
        await Task.yield()
    }
    rig.linkClock.advance(by: 30)
    await opened
    #expect(rig.loader.state(Calls.runChanges, run) == .failed(.noAnswer))
    await farEnd.write(changesAnswer(id(call), at: 4))
    #expect(await nextIsOnlyARead(rig, farEnd))
    #expect(
        rig.loader.state(Calls.runChanges, run)
            == .loaded(RunChangesReturns(changes: [], atPos: 4)))
}

@MainActor @Test(.timeLimit(.minutes(1))) func anAnswerThatDoesNotReadIsShownAsSuch() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    async let opened: Void = rig.loader.open(Calls.runChanges, run)
    let call = await sent(farEnd)
    await farEnd.write(
        Array(#"{"jsonrpc":"2.0","id":\#(id(call)),"result":{"changes":7}}"#.utf8) + [10])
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
    let call = await sent(farEnd)
    await rig.loader.open(Calls.runChanges, run)
    #expect(await nextIsOnlyARead(rig, farEnd))
    await farEnd.write(changesAnswer(id(call), at: 7))
    await first
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReadClosedDuringItsWaitIsNotSentAgain() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    async let opened: Void = rig.loader.open(Calls.runChanges, run)
    let call = await sent(farEnd)
    await farEnd.write(refusal(id(call), kind: "transient", reason: "made_up"))
    await rig.loaderWaits()
    rig.loader.close(Calls.runChanges, run)
    rig.loaderClock.advance(by: 1)
    await opened
    #expect(await nextIsOnlyARead(rig, farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aScreenReadingAStateIsToldWhenItChanges() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    async let opened: Void = rig.loader.open(Calls.runChanges, run)
    let call = await sent(farEnd)
    let told = Told()
    withObservationTracking {
        _ = rig.loader.state(Calls.runChanges, run)
    } onChange: {
        told.mark()
    }
    await farEnd.write(changesAnswer(id(call), at: 7))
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
