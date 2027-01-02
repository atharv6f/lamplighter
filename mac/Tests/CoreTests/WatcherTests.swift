// The watcher's eleven states and each arrow between them, on hand-moved
// clocks: the command's check, the socket opening or not, what launchd says,
// a drop, the waits between tries, and each way the app cannot talk.

@testable import Core
import Foundation
import LinkRecords
import Ports
import TestKit
import Testing

private let home = "/Users/made-up"
private let checkout = "/Users/made-up/Lamplighter"
private let commandPath = "/Users/made-up/Lamplighter/bin/lamplighter"
private let socket = "/Users/made-up/.lamplighter/service.sock"

/// A command runner whose `service_state` gives what the test last set, and
/// counts the times it was asked.
private actor ServiceStateScript: CommandRunner {
    var output = Array(#"{"ok": true, "running": true, "heartbeat_at": null}"#.utf8)
    var code = 0
    private(set) var runs = 0

    func set(_ text: String, code: Int = 0) {
        output = Array(text.utf8)
        self.code = code
    }

    func run(_ command: Command, input: [UInt8], timeLimit: Double, outputCap: Int) async
        -> ShortRun
    {
        runs += 1
        return ShortRun(
            ending: .exited(code: code), output: output, outputCut: false, errorByteCount: 0)
    }

    func start(_ command: Command, input: [UInt8], timeLimit: Double?, lineCap: Int) async
        -> LongRunStart
    {
        .couldNotStart
    }
}

private func folder(_ path: String, owner: Int = 501, mode: Int = 0o755) -> PathFacts {
    PathFacts(
        path: path, kind: .folder, ownerNumber: owner, permissions: mode,
        accessListAllowsWriting: false)
}

private func hello(_ capabilities: [String], role: String = "service") -> LinkHelloReturns {
    LinkHelloReturns(
        protocol: 1, minor: 0, role: LinkRole(rawValue: role), capabilities: capabilities,
        limits: LinkLimits(frameBytes: 1_048_576, page: 200, textChars: 16_000),
        owner: OwnerFacts(phonePaired: false), proofs: [], codeRevision: "made-up")
}

private func message(_ method: String, _ params: some Encodable) -> [UInt8] {
    Array(#"{"jsonrpc":"2.0","method":"\#(method)","params":\#(encodedJSON(params))}"#.utf8)
        + [10]
}

@MainActor private final class WatcherRig {
    let watcherClock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let linkClock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let tree = MadeUpTree(userNumber: 501, home: home, temporary: "/private/tmp/made-up")
    let transport = PipeTransport(listeningOn: [])
    let script = ServiceStateScript()
    let source: Source
    let reader: ReaderKeeper
    let watcher: Watcher
    private var running: Task<Void, Never>?

    init(commandThere: Bool = true) {
        source = Source(
            role: .service, transport: transport, clock: linkClock, log: LogList(),
            appVersion: "0.0.1")
        let steps = StepRunner(
            commandPath: commandPath, checkoutFolder: checkout, commands: script, files: tree,
            log: LogList(), notSetUp: { false })
        let transport = transport
        let linkClock = linkClock
        reader = ReaderKeeper(
            steps: steps, files: tree, ids: CountingIds(), clock: watcherClock,
            makeSource: {
                Source(
                    role: .reader, transport: transport, clock: linkClock, log: LogList(),
                    appVersion: "0.0.1")
            })
        watcher = Watcher(
            source: source, steps: steps, files: tree, clock: watcherClock, socketPath: socket,
            reader: reader)
        tree.add(folder(checkout))
        tree.add(folder(checkout + "/bin"))
        if commandThere {
            addCommand()
        }
    }

    func addCommand() {
        tree.add(
            PathFacts(
                path: commandPath, kind: .file, ownerNumber: 501, permissions: 0o755,
                accessListAllowsWriting: false))
    }

    func start() {
        running = Task { await watcher.run() }
    }

    func stop() async {
        running?.cancel()
        await running?.value
    }

    /// Waits until the condition holds. A time limit cancels the test, and a
    /// loop that never asks would hold it for ever.
    func until(_ condition: () async -> Bool) async {
        while !(await condition()), !Task.isCancelled {
            await Task.yield()
        }
    }

    /// Waits until the watcher waits on its clock.
    func watcherWaits() async {
        await until { watcherClock.waitCount > 0 }
    }

    /// Answers the next hello and, when `watch` is listed, opens the stream
    /// from a snapshot with the status given.
    func linkUp(_ capabilities: [String], status: Status = MadeUp.status("serving")) async
        -> PipeFarEnd
    {
        let farEnd = await transport.nextFarEnd()
        let call = await sentCall(farEnd)
        await farEnd.write(resultLine(callNumber(call), hello(capabilities)))
        if capabilities.contains("watch") {
            let open = await sentCall(farEnd)
            await farEnd.write(
                resultLine(callNumber(open), MadeUp.snapshot(head: 1, status: status)))
        }
        return farEnd
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCommandThatFailsItsCheckIsNotSetUpUntilSetUpIsDone()
    async
{
    let rig = WatcherRig(commandThere: false)
    rig.start()
    await rig.until { rig.watcher.state == .notSetUp(.command(.commandMissing)) }
    #expect(await rig.transport.tries == 0)
    // Nothing moves it on but the set-up.
    rig.watcherClock.advance(by: 3600)
    #expect(rig.watcher.state == .notSetUp(.command(.commandMissing)))
    rig.addCommand()
    await rig.transport.listen(on: socket)
    rig.watcher.setUpDone()
    _ = await rig.linkUp(["link", "watch"])
    await rig.until { rig.watcher.state == .catchingUp }
    await rig.stop()
}

@MainActor @Test(.timeLimit(.minutes(1))) func aLinkCatchesUpThenFollowsTheStatus() async {
    let rig = WatcherRig()
    await rig.transport.listen(on: socket)
    rig.start()
    #expect(rig.watcher.state == .connecting)
    let farEnd = await rig.linkUp(["link", "watch"], status: MadeUp.status("reading"))
    await rig.until { rig.watcher.state == .catchingUp }
    await farEnd.write(message("watch.caught_up", WatchCaughtUpParams(pos: 1)))
    await rig.until { rig.watcher.state == .reading }
    let states: [(String, WatcherState)] = [
        ("serving", .serving), ("safe_mode", .safeMode),
        ("made_up", .notKnown(ServiceState(rawValue: "made_up"))),
    ]
    for (value, expected) in states {
        await farEnd.write(
            message(
                "watch.signal",
                WatchSignalParams(signal: .status(StatusSignal(status: MadeUp.status(value))))))
        await rig.until { rig.watcher.state == expected }
    }
    // launchd is never asked while linked.
    #expect(await rig.script.runs == 0)
    await rig.stop()
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSourceWithNoStreamIsCaughtUpOnceItsReadsAreIn()
    async
{
    let rig = WatcherRig()
    await rig.transport.listen(on: socket)
    rig.start()
    let farEnd = await rig.linkUp(["link"])
    await rig.until { rig.watcher.state == .catchingUp }
    let read = await sentCall(farEnd)
    #expect(read["method"] == .string("status.get"))
    await farEnd.write(
        resultLine(
            callNumber(read),
            StatusGetReturns(status: MadeUp.status("serving"), revs: [:], atPos: 1)))
    await rig.until { rig.watcher.state == .serving }
    await rig.stop()
}

@MainActor @Test(.timeLimit(.minutes(1))) func whatLaunchdSaysNamesTheStateWhileTheSocketIsShut()
    async
{
    let cases: [(String, WatcherState)] = [
        (#"{"ok": true, "running": true, "heartbeat_at": null}"#, .starting),
        (
            #"{"ok": true, "running": false, "heartbeat_at": "2026-12-11T14:16:00Z"}"#,
            .notRunning(since: Time(text: "2026-12-11T14:16:00Z")!)
        ),
        (#"{"ok": true, "running": false, "heartbeat_at": null}"#, .notSetUp(.neverRan)),
        (#"{"ok": true, "running": false}"#, .notSetUp(.neverRan)),
    ]
    for (result, expected) in cases {
        let rig = WatcherRig()
        await rig.script.set(result)
        rig.start()
        await rig.until { rig.watcher.state == expected }
        #expect(rig.watcher.stateStepFailure == nil)
        await rig.stop()
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func neverRunHereStopsTrying() async {
    let rig = WatcherRig()
    await rig.script.set(#"{"ok": true, "running": false, "heartbeat_at": null}"#)
    rig.start()
    await rig.until { rig.watcher.state == .notSetUp(.neverRan) }
    rig.watcherClock.advance(by: 3600)
    #expect(await rig.transport.tries == 1)
    await rig.stop()
}

@MainActor @Test(.timeLimit(.minutes(1))) func aServiceJustInstalledHasAWhileToStart() async {
    let rig = WatcherRig()
    await rig.script.set(#"{"ok": true, "running": false, "heartbeat_at": null}"#)
    rig.start()
    await rig.until { rig.watcher.state == .notSetUp(.neverRan) }
    rig.watcher.setUpDone()
    await rig.until { rig.watcher.state == .starting }
    for _ in 0..<5 {
        await rig.watcherWaits()
        #expect(rig.watcher.state == .starting)
        rig.watcherClock.advance(by: 5)
    }
    // After half a minute it is not coming.
    while rig.watcher.state == .starting, !Task.isCancelled {
        await rig.watcherWaits()
        rig.watcherClock.advance(by: 5)
        for _ in 0..<50 { await Task.yield() }
    }
    #expect(rig.watcher.state == .notSetUp(.neverRan))
    await rig.stop()
}

@MainActor @Test(.timeLimit(.minutes(1))) func eachTryWaitsTwiceAsLongUpToFiveSeconds() async {
    let rig = WatcherRig()
    rig.start()
    await rig.until { rig.watcher.state == .starting }
    for (wait, tries) in [(0.25, 2), (0.5, 3), (1, 4), (2, 5), (4, 6), (5, 7), (5, 8)] {
        await rig.watcherWaits()
        rig.watcherClock.advance(by: wait - 0.01)
        // The wait has not ended: the clock still holds it.
        #expect(rig.watcherClock.waitCount == 1, "before \(wait)")
        rig.watcherClock.advance(by: 0.01)
        await rig.until { await rig.transport.tries == tries }
    }
    await rig.stop()
}

@MainActor @Test(.timeLimit(.minutes(1))) func launchdIsAskedAtMostEveryTwoSeconds() async {
    let rig = WatcherRig()
    rig.start()
    await rig.until { rig.watcher.state == .starting }
    #expect(await rig.script.runs == 1)
    // Tries after 0.25, 0.5 and 1 second come before two seconds have gone.
    for wait in [0.25, 0.5, 1.0] {
        await rig.watcherWaits()
        rig.watcherClock.advance(by: wait)
    }
    await rig.watcherWaits()
    #expect(await rig.script.runs == 1)
    // The try after 1.75 + 2 seconds asks again.
    rig.watcherClock.advance(by: 2)
    await rig.until { await rig.script.runs == 2 }
    await rig.stop()
}

@MainActor @Test(.timeLimit(.minutes(1))) func aFailedServiceStateStaysWhereItWasAndSaysSo() async {
    let rig = WatcherRig()
    await rig.script.set("not json", code: 1)
    rig.start()
    await rig.watcherWaits()
    #expect(rig.watcher.state == .connecting)
    #expect(
        rig.watcher.stateStepFailure
            == .failed(StepFailure(reason: "bad_output", message: nil, ending: .exited(code: 1))))
    // Fields that do not fit are a failure too.
    await rig.script.set(#"{"ok": true, "running": "yes"}"#)
    rig.watcherClock.advance(by: 0.25)
    rig.watcherClock.advance(by: 2)
    await rig.until { await rig.script.runs == 2 }
    await rig.watcherWaits()
    #expect(rig.watcher.state == .connecting)
    #expect(rig.watcher.stateStepFailure != nil)
    await rig.stop()
}

@MainActor @Test(.timeLimit(.minutes(1))) func aDropIsReconnectingAtOnceAndLaunchdIsAskedAgain()
    async
{
    let rig = WatcherRig()
    rig.start()
    await rig.until { rig.watcher.state == .starting }
    await rig.transport.listen(on: socket)
    await rig.watcherWaits()
    rig.watcherClock.advance(by: 0.25)
    let first = await rig.linkUp(["link", "watch"])
    await rig.until { rig.watcher.state == .catchingUp }
    // The service goes away and comes straight back: the state is
    // "Reconnecting" from the drop until the next hello.
    await first.close()
    let second = await rig.transport.nextFarEnd()
    #expect(rig.watcher.state == .reconnecting)
    #expect(!rig.source.store.caughtUp)
    await rig.transport.stopListening(on: socket)
    // A hello that is cut off waits a little before the next try.
    await second.close()
    await rig.watcherWaits()
    rig.watcherClock.advance(by: 0.25)
    // With the socket shut, launchd is asked at once, even though it was
    // last asked less than two seconds ago on this clock.
    await rig.until { await rig.script.runs == 2 }
    await rig.until { rig.watcher.state == .starting }
    await rig.stop()
}

@MainActor @Test(.timeLimit(.minutes(1))) func threeUnansweredHellosCannotTalkUntilTheNextMinute()
    async
{
    let rig = WatcherRig()
    await rig.transport.listen(on: socket)
    rig.start()
    for round in 0..<3 {
        let farEnd = await rig.transport.nextFarEnd()
        _ = await sentCall(farEnd)
        await farEnd.close()
        // The first two are followed by a short wait, the third by none.
        if round < 2 {
            await rig.watcherWaits()
            rig.watcherClock.advance(by: 5)
        }
    }
    await rig.until { rig.watcher.state == .cannotTalk(.noAnswers) }
    await rig.watcherWaits()
    rig.watcherClock.advance(by: 59)
    // The minute's wait is still held by the clock.
    #expect(rig.watcherClock.waitCount == 1)
    #expect(rig.watcher.state == .cannotTalk(.noAnswers))
    rig.watcherClock.advance(by: 1)
    _ = await rig.linkUp(["link", "watch"])
    await rig.until { rig.watcher.state == .catchingUp }
    await rig.stop()
}

@MainActor @Test(.timeLimit(.minutes(1))) func tryAgainEndsTheMinuteAtOnce() async {
    let rig = WatcherRig()
    await rig.transport.listen(on: socket)
    rig.start()
    let farEnd = await rig.transport.nextFarEnd()
    let call = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(call), hello(["link"], role: "trial")))
    await rig.until { rig.watcher.state == .cannotTalk(.wrongRole(.trial)) }
    await rig.watcherWaits()
    rig.watcher.tryAgain()
    _ = await rig.linkUp(["link", "watch"])
    await rig.until { rig.watcher.state == .catchingUp }
    await rig.stop()
}

@MainActor @Test(.timeLimit(.minutes(1))) func anotherVersionOfTheLinkCannotTalk() async {
    let rig = WatcherRig()
    await rig.transport.listen(on: socket)
    rig.start()
    let farEnd = await rig.transport.nextFarEnd()
    let call = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(callNumber(call), kind: "refused", reason: "version_not_spoken"))
    await rig.until {
        if case .cannotTalk(.versionNotSpoken) = rig.watcher.state { true } else { false }
    }
    await rig.stop()
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSocketFolderOthersCanWriteCannotTalk() async {
    let rig = WatcherRig()
    await rig.transport.listen(on: socket)
    rig.tree.add(folder(home + "/.lamplighter", mode: 0o777))
    rig.start()
    await rig.until { rig.watcher.state == .cannotTalk(.socketFolder(.writable)) }
    #expect(await rig.transport.tries == 0)
    await rig.stop()
}

@Test func eachProblemOfTheSocketFolderIsFound() {
    let tree = MadeUpTree(userNumber: 501, home: home, temporary: "/private/tmp/made-up")
    let place = home + "/.lamplighter"
    #expect(problem(withSocketFolderOf: socket, files: tree) == nil)
    let cases: [(PathFacts, SocketFolderProblem?)] = [
        (folder(place, mode: 0o700), nil),
        (folder(place, owner: 502), .notOwned),
        (folder(place, mode: 0o775), .writable),
        (
            PathFacts(
                path: place, kind: .folder, ownerNumber: 501, permissions: 0o700,
                accessListAllowsWriting: true), .writable
        ),
        (
            PathFacts(
                path: place, kind: .link, ownerNumber: 501, permissions: 0o755,
                accessListAllowsWriting: false), .notAFolder
        ),
    ]
    for (facts, expected) in cases {
        tree.add(facts)
        #expect(problem(withSocketFolderOf: socket, files: tree) == expected, "\(facts)")
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func linesThatCannotBeReadAfterStartingAgainCannotTalk()
    async
{
    let rig = WatcherRig()
    await rig.transport.listen(on: socket)
    rig.start()
    // Each connection links, then sends a line that is not JSON: a breach.
    for _ in 0..<6 {
        let farEnd = await rig.linkUp(["link"])
        await farEnd.write(Array("not json\n".utf8))
        await rig.until { rig.watcher.state != .catchingUp && rig.watcher.state != .serving }
        if rig.watcherClock.waitCount > 0 {
            rig.watcherClock.advance(by: 5)
        }
    }
    await rig.until { rig.watcher.state == .cannotTalk(.unreadable) }
    await rig.stop()
}

@Test func theResultOfServiceStateIsReadAsTheBackendWritesIt() {
    let alive = ServiceStateResult([
        "running": .bool(false), "heartbeat_at": .string("2026-12-11T14:16:00Z"),
    ])
    #expect(alive?.running == false)
    #expect(alive?.lastAlive == Time(text: "2026-12-11T14:16:00Z"))
    let bad: [[String: Json]] = [
        [:], ["running": .string("yes")],
        ["running": .bool(false), "heartbeat_at": .string("today")],
        ["running": .bool(false), "heartbeat_at": .int(3)],
    ]
    for fields in bad {
        #expect(ServiceStateResult(fields) == nil, "\(fields)")
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func theReaderRunsWhileTheServiceIsNotRunning() async {
    let rig = WatcherRig()
    await rig.script.set(#"{"ok": true, "running": false, "heartbeat_at": "2026-12-11T14:16:00Z"}"#)
    rig.start()
    await rig.until { if case .notRunning = rig.watcher.state { true } else { false } }
    // Nothing in this made-up Mac lets a reader start, so it cannot read.
    await rig.until { rig.reader.state == .couldNotRead }
    await rig.script.set(#"{"ok": true, "running": true, "heartbeat_at": null}"#)
    // Past the two seconds, launchd is asked again and says the process runs.
    while rig.watcher.state != .starting, !Task.isCancelled {
        await rig.watcherWaits()
        rig.watcherClock.advance(by: 5)
    }
    await rig.until { rig.reader.state == .off }
    await rig.stop()
}

/// The next call sent with the method named, past any base reads before it.
private func sentCall(named method: String, from farEnd: PipeFarEnd) async -> [String: Json] {
    while true {
        let call = await sentCall(farEnd)
        if call.isEmpty || call["method"] == .string(method) { return call }
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func sleepClosesTheStreamAndWakingConnectsFromThePlace()
    async
{
    let rig = WatcherRig()
    await rig.transport.listen(on: socket)
    rig.start()
    let first = await rig.linkUp(["link", "watch"])
    await first.write(message("watch.caught_up", WatchCaughtUpParams(pos: 4)))
    await rig.until { rig.watcher.state == .serving }
    // Waking with no sleep before it, and the other events, leave the link.
    for event in MacEvent.allCases where event != .willSleep {
        rig.watcher.macEvent(event)
    }
    rig.watcher.macEvent(.willSleep)
    let close = await sentCall(named: "watch.close", from: first)
    #expect(close["method"] == .string("watch.close"))
    await first.write(resultLine(callNumber(close), WatchCloseReturns()))
    #expect(await rig.transport.tries == 1)
    #expect(rig.source.client.isConnected)
    #expect(rig.watcher.state == .serving)
    // The connection that slept is closed, and a new one opens the stream
    // from the place the store holds.
    rig.watcher.macEvent(.woke)
    #expect(await sentCall(named: "never sent", from: first).isEmpty)
    let second = await rig.transport.nextFarEnd()
    let greeting = await sentCall(second)
    await second.write(resultLine(callNumber(greeting), hello(["link", "watch"])))
    let open = await sentCall(second)
    #expect(open["method"] == .string("watch.open"))
    #expect(open["params"] == .object(["after_pos": .int(4)]))
    // A second waking with no sleep in between leaves the new link.
    rig.watcher.macEvent(.woke)
    await rig.until { rig.source.client.isConnected }
    #expect(await rig.transport.tries == 2)
    await rig.stop()
}
