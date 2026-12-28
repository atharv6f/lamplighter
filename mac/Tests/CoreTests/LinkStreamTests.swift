// The stream: `watch.open` and its snapshot, the three messages, a message
// that does not read, the breach rule, what the client does not know, and
// the reads a store asks for.

import Core
import Foundation
import LinkRecords
import Ports
import TestKit
import Testing

private let socket = "/made-up/service.sock"
private let everything = ["link", "watch", "sessions", "operations", "signed_confirmation"]

private func hello(_ capabilities: [String], role: LinkRole) -> LinkHelloReturns {
    LinkHelloReturns(
        protocol: 1, minor: 0, role: role, capabilities: capabilities,
        limits: LinkLimits(frameBytes: 1_048_576, page: 200, textChars: 16_000),
        owner: OwnerFacts(phonePaired: false), proofs: [], codeRevision: "made-up")
}

private func json(_ value: some Encodable) -> String {
    String(decoding: (try? JSONEncoder().encode(value)) ?? Data(), as: UTF8.self)
}

private func answer(_ id: Int, _ result: some Encodable) -> [UInt8] {
    Array(#"{"jsonrpc":"2.0","id":\#(id),"result":\#(json(result))}"#.utf8) + [10]
}

private func message(_ method: String, _ params: some Encodable) -> [UInt8] {
    message(method, json(params))
}

private func message(_ method: String, _ params: String) -> [UInt8] {
    Array(#"{"jsonrpc":"2.0","method":"\#(method)","params":\#(params)}"#.utf8) + [10]
}

private func changes(_ pos: Pos, _ changes: Change...) -> WatchChangesParams {
    WatchChangesParams(
        pos: pos, at: Time(Date(timeIntervalSince1970: 1_796_854_504)), changes: changes)
}

/// A line the client sent, read as an object.
private func sent(_ farEnd: PipeFarEnd) async -> [String: Json] {
    guard let line = await farEnd.readLine(),
        let object = try? JSONDecoder().decode([String: Json].self, from: Data(line))
    else { return [:] }
    return object
}

@MainActor private final class StreamRig {
    let store = Store()
    let transport = PipeTransport(listeningOn: [socket])
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let log = LogList()
    let client: LinkClient
    let role: LinkRole
    var toldScreens: [StoreFollowUp] = []
    /// What the client said arrived, line by line, as plain words.
    var arrivals: [[String]] = []

    init(role: String = "service") {
        self.role = LinkRole(rawValue: role)
        client = LinkClient(
            store: store, transport: transport,
            clock: clock, log: log,
            role: self.role, appVersion: "0.0.1")
        client.screensMustKnow = { [weak self] in self?.toldScreens.append($0) }
        client.arrived = { [weak self] in self?.arrivals.append($0.map(words)) }
    }

    /// Connects, answering the hello and then `watch.open` with the snapshot
    /// or the line given, and gives what connecting gave, the far end and
    /// the `watch.open` the client sent.
    func connect(
        _ snapshot: WatchOpenReturns, capabilities: [String] = everything,
        watchAnswer: [UInt8]? = nil
    ) async -> (Connecting, PipeFarEnd, [String: Json]) {
        async let connecting = client.connect(path: socket)
        let farEnd = await transport.nextFarEnd()
        let first = await sent(farEnd)
        guard case .int(let helloId) = first["id"] else { return (.noAnswer, farEnd, [:]) }
        await farEnd.write(answer(helloId, hello(capabilities, role: role)))
        let open = await sent(farEnd)
        guard case .int(let openId) = open["id"] else { return (await connecting, farEnd, [:]) }
        await farEnd.write(watchAnswer ?? answer(openId, snapshot))
        return (await connecting, farEnd, open)
    }

    /// Writes a line, then waits until the client has taken every line before
    /// it, by a read whose answer comes after.
    func write(_ line: [UInt8], to farEnd: PipeFarEnd) async {
        await farEnd.write(line)
        async let read = client.read(Calls.statusGet, StatusGetParams()) { _ in }
        let call = await sent(farEnd)
        if case .int(let id) = call["id"] {
            await farEnd.write(
                answer(id, StatusGetReturns(status: MadeUp.status(), revs: [:], atPos: 0)))
        }
        _ = await read
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func theStreamOpensAndItsMessagesReachTheStore() async {
    let rig = StreamRig()
    let (connecting, farEnd, open) = await rig.connect(MadeUp.snapshot(head: 10))
    #expect(connecting == .linked)
    #expect(open["method"] == .string("watch.open"))
    #expect(open["params"] == .object([:]))
    await rig.write(
        message(
            "watch.changes", changes(11, .session(SessionChange(session: MadeUp.session("s1"))))),
        to: farEnd)
    await rig.write(message("watch.caught_up", WatchCaughtUpParams(pos: 11)), to: farEnd)
    await rig.write(
        message(
            "watch.signal",
            WatchSignalParams(
                signal: .queue(QueueSignal(session: SessionId(rawValue: "s1"), ahead: 1)))),
        to: farEnd)
    #expect(rig.store.sessions[SessionId(rawValue: "s1")] == MadeUp.session("s1"))
    #expect(rig.store.caughtUp)
    #expect(rig.store.placesInLine == [SessionId(rawValue: "s1"): 1])
}

@MainActor @Test(.timeLimit(.minutes(1))) func theLogSaysWhenTheLinkOpensCatchesUpAndEnds() async {
    let rig = StreamRig()
    let (_, farEnd, _) = await rig.connect(MadeUp.snapshot(head: 10))
    rig.clock.advance(by: 2)
    await rig.write(message("watch.caught_up", WatchCaughtUpParams(pos: 10)), to: farEnd)
    rig.clock.advance(by: 3)
    await farEnd.close()
    #expect(await rig.client.waitForEnd() == .closed)
    #expect(
        rig.log.events == [
            LogEvent("link_opened"),
            LogEvent("caught_up", [LogField("took", .seconds(2))]),
            LogEvent(
                "link_ended", [LogField("why", .word("closed")), LogField("open_for", .seconds(5))]),
        ])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCatchUpStillGoingWhenTheLinkEndsSaysForHowLong()
    async
{
    let rig = StreamRig()
    let (_, farEnd, _) = await rig.connect(MadeUp.snapshot(head: 10))
    rig.clock.advance(by: 4)
    await farEnd.close()
    #expect(await rig.client.waitForEnd() == .closed)
    #expect(
        rig.log.events.last
            == LogEvent(
                "link_ended",
                [
                    LogField("why", .word("closed")), LogField("open_for", .seconds(4)),
                    LogField("catching_up_for", .seconds(4)),
                ]))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCaughtUpRightBehindTheSnapshotEndsTheCatchUp()
    async
{
    let rig = StreamRig()
    async let connecting = rig.client.connect(path: socket)
    let farEnd = await rig.transport.nextFarEnd()
    let helloCall = await sent(farEnd)
    await farEnd.write(answer(callId(helloCall), hello(everything, role: rig.role)))
    let openCall = await sent(farEnd)
    await farEnd.write(
        answer(callId(openCall), MadeUp.snapshot(head: 10))
            + message("watch.caught_up", WatchCaughtUpParams(pos: 10)))
    #expect(await connecting == .linked)
    await farEnd.close()
    #expect(await rig.client.waitForEnd() == .closed)
    #expect(
        rig.log.events.last
            == LogEvent(
                "link_ended", [LogField("why", .word("closed")), LogField("open_for", .seconds(0))]
            ))
}

private func callId(_ call: [String: Json]) -> Int {
    guard case .int(let id) = call["id"] else { return -1 }
    return id
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNewConnectionOpensTheStreamFromThePlaceApplied()
    async
{
    let rig = StreamRig()
    let (_, farEnd, _) = await rig.connect(MadeUp.snapshot(head: 10))
    await rig.write(message("watch.caught_up", WatchCaughtUpParams(pos: 14)), to: farEnd)
    await rig.client.close()
    #expect(await sent(farEnd)["method"] == .string("watch.close"))
    let (connecting, _, open) = await rig.connect(MadeUp.snapshot(head: 14))
    #expect(connecting == .linked)
    #expect(open["params"] == .object(["after_pos": .int(14)]))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusedStreamIsABreach() async {
    let rig = StreamRig()
    let refusal =
        Array(
            #"{"jsonrpc":"2.0","id":2,"error":{"code":-32000,"message":"m","data":{"kind":"invalid_input","effect":"none","reason":"already_watching","message":{"text":"made-up","source":"harness","unseen":[],"cut":false}}}}"#
                .utf8) + [10]
    let (connecting, _, _) = await rig.connect(MadeUp.snapshot(head: 1), watchAnswer: refusal)
    #expect(connecting == .breach)
    #expect(rig.client.breachesInARow == 1)
    #expect(rig.client.isConnected == false)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aMessageThatDoesNotReadIsABreachAndNoneOfItIsApplied()
    async
{
    let rig = StreamRig()
    let (_, farEnd, _) = await rig.connect(MadeUp.snapshot(head: 10))
    let good = json(Change.session(SessionChange(session: MadeUp.session("s1"))))
    let broken = #"{"kind":"run","run":{"id":"r1"}}"#
    await farEnd.write(
        message(
            "watch.changes",
            #"{"pos":11,"at":"2026-12-09T22:15:04Z","changes":[\#(good),\#(broken)]}"#))
    #expect(await rig.client.waitForEnd() == .breach)
    #expect(rig.store.sessions.isEmpty)
    #expect(rig.store.appliedPlace == 10)
}

@MainActor @Test(.timeLimit(.minutes(1))) func afterThreeBreachesInARowTheStreamStartsFromNow()
    async
{
    let rig = StreamRig()
    var (_, farEnd, _) = await rig.connect(MadeUp.snapshot(head: 10))
    await rig.write(
        message(
            "watch.changes", changes(11, .session(SessionChange(session: MadeUp.session("s1"))))),
        to: farEnd)
    for _ in 1...2 {
        await farEnd.write(Array("not json\n".utf8))
        #expect(await rig.client.waitForEnd() == .breach)
        (_, farEnd, _) = await rig.connect(MadeUp.snapshot(head: 11))
    }
    // Two breaches in a row keep what the store knows.
    #expect(rig.client.breachesInARow == 2)
    #expect(rig.store.readAgainAfterBreaches == false)
    #expect(rig.store.sessions.count == 1)
    #expect(rig.toldScreens.isEmpty)
    await farEnd.write(Array("not json\n".utf8))
    #expect(await rig.client.waitForEnd() == .breach)
    _ = await rig.connect(MadeUp.snapshot(head: 11))
    #expect(rig.client.breachesInARow == 3)
    #expect(rig.store.readAgainAfterBreaches)
    #expect(rig.store.sessions.isEmpty)
    #expect(rig.toldScreens == [.everyScreenReadsAgain])
}

@MainActor @Test(.timeLimit(.minutes(1))) func theConnectionAfterThreeBreachesOpensWithNoPlace()
    async
{
    let rig = StreamRig()
    var (_, farEnd, _) = await rig.connect(MadeUp.snapshot(head: 10))
    var open: [String: Json] = [:]
    for _ in 1...3 {
        await farEnd.write(Array("[]\n".utf8))
        _ = await rig.client.waitForEnd()
        (_, farEnd, open) = await rig.connect(MadeUp.snapshot(head: 20))
    }
    #expect(open["params"] == .object([:]))
    // A change applied starts the count again.
    await rig.write(
        message(
            "watch.changes", changes(21, .session(SessionChange(session: MadeUp.session("s1"))))),
        to: farEnd)
    #expect(rig.client.breachesInARow == 0)
}

@MainActor @Test(.timeLimit(.minutes(1))) func whatTheClientDoesNotKnowIsIgnored() async {
    let plain = StreamRig()
    let marked = StreamRig()
    let (_, plainEnd, _) = await plain.connect(MadeUp.snapshot(head: 10))
    let (_, markedEnd, _) = await marked.connect(MadeUp.snapshot(head: 10))
    let session = json(MadeUp.session("s1"))
    let sessionWithMore =
        session.replacingOccurrences(of: #""mode":"auto""#, with: #""mode":"made_up_mode""#)
        .dropLast() + #","made_up_field":{"a":[1]}}"#
    await plain.write(
        message(
            "watch.changes",
            #"{"pos":11,"at":"2026-12-09T22:15:04Z","changes":[{"kind":"session","session":\#(session)}]}"#
        ),
        to: plainEnd)
    await marked.write(
        message(
            "watch.changes",
            #"{"pos":11,"at":"2026-12-09T22:15:04Z","made_up":1,"changes":[{"kind":"made_up_change","x":1},{"kind":"session","session":\#(sessionWithMore)}]}"#
        ),
        to: markedEnd)
    await marked.write(
        message("watch.signal", #"{"signal":{"kind":"made_up_signal"}}"#), to: markedEnd)
    await marked.write(message("watch.made_up", #"{"anything":true}"#), to: markedEnd)
    #expect(marked.client.isConnected)
    #expect(marked.store.appliedPlace == plain.store.appliedPlace)
    #expect(Set(marked.store.sessions.keys) == Set(plain.store.sessions.keys))
    // The unknown mode is kept as its own value, not taken for a known one.
    #expect(
        marked.store.sessions[SessionId(rawValue: "s1")]?.mode
            == PermissionMode(rawValue: "made_up_mode"))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aDroppedSignalSendsTheReadsItsCapabilitiesAllow()
    async
{
    let rig = StreamRig()
    let (_, farEnd, _) = await rig.connect(
        MadeUp.snapshot(head: 10), capabilities: ["link", "watch", "operations"])
    await farEnd.write(
        message("watch.signal", WatchSignalParams(signal: .dropped(DroppedSignal()))))
    var methods: Set<String> = []
    for _ in 1...2 {
        if case .string(let method) = await sent(farEnd)["method"] { methods.insert(method) }
    }
    #expect(methods == ["status.get", "operation.list"])
    // `session.waiting` needs `sessions`, which this service does not offer,
    // so the next line is the read made here.
    #expect(await nextIsOnlyARead(rig, farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aKeyNoticeOnTheTrialSourceReadsNothing() async {
    let rig = StreamRig(role: "trial")
    let (_, farEnd, _) = await rig.connect(MadeUp.snapshot(head: 10))
    await rig.write(
        message(
            "watch.changes",
            changes(11, .notice(NoticeChange(notice: MadeUp.notice("n1", kind: "key_enrolled"))))),
        to: farEnd)
    #expect(await nextIsOnlyARead(rig, farEnd))
}

/// Makes a read and says whether the next line the client sends is that
/// read, so no line was sent before it.
@MainActor private func nextIsOnlyARead(_ rig: StreamRig, _ farEnd: PipeFarEnd) async -> Bool {
    async let read = rig.client.read(Calls.folderList, FolderListParams()) { _ in }
    let call = await sent(farEnd)
    guard case .int(let id) = call["id"] else { return false }
    await farEnd.write(
        answer(id, FolderListReturns(folders: [], rev: Rev(rawValue: "r"), atPos: 10)))
    _ = await read
    return call["method"] == .string("folder.list")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aKeyNoticeReadsTheKeysAgainOnTheMainSource() async {
    let rig = StreamRig()
    let (_, farEnd, _) = await rig.connect(MadeUp.snapshot(head: 10))
    await farEnd.write(
        message(
            "watch.changes",
            changes(11, .notice(NoticeChange(notice: MadeUp.notice("n1", kind: "key_enrolled"))))))
    #expect(await sent(farEnd)["method"] == .string("key.list"))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aStartOverIsToldToTheScreens() async {
    let rig = StreamRig()
    _ = await rig.connect(MadeUp.snapshot(head: 10, startOver: true))
    #expect(rig.toldScreens == [.everyScreenReadsAgain])
}

/// An arrival as plain words, to compare.
private func words(_ arrival: ReadArrival) -> String {
    switch arrival {
    case .marksMoved(let names): "marks \(names.sorted())"
    case .statusSignal: "status"
    case .programsChanged: "programs"
    case .run(let run): "run \(run.id.rawValue)"
    case .item(_, let session): "item \(session.rawValue)"
    case .notice(let notice): "notice \(notice.id.rawValue)"
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func eachLineAppliedSaysWhatArrived() async {
    let rig = StreamRig()
    let (_, farEnd, _) = await rig.connect(MadeUp.snapshot(head: 10))
    await rig.write(
        message(
            "watch.changes",
            changes(
                11, .session(SessionChange(session: MadeUp.session("s1"))),
                .run(RunChange(run: MadeUp.run("r1", session: "s1"))),
                .item(
                    ItemChange(
                        session: SessionId(rawValue: "s1"),
                        item: MadeUp.messageItem("i1", second: 1))),
                .notice(NoticeChange(notice: MadeUp.notice("n1"))))),
        to: farEnd)
    await rig.write(
        message(
            "watch.signal",
            WatchSignalParams(signal: .status(StatusSignal(status: MadeUp.status())))),
        to: farEnd)
    await rig.write(
        message(
            "watch.signal",
            #"{"signal":{"kind":"collection","name":"skills","rev":"s2"}}"#),
        to: farEnd)
    #expect(
        rig.arrivals == [
            [], ["run r1", "item s1", "notice n1"], ["status"], [],
        ])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aStatusReadAfterADroppedSignalSaysMarksMayHaveMoved()
    async
{
    let rig = StreamRig()
    let (_, farEnd, _) = await rig.connect(
        MadeUp.snapshot(head: 10), capabilities: ["link", "watch"])
    await farEnd.write(
        message("watch.signal", WatchSignalParams(signal: .dropped(DroppedSignal()))))
    let call = await sent(farEnd)
    #expect(call["method"] == .string("status.get"))
    guard case .int(let id) = call["id"] else { return }
    await rig.write(
        answer(
            id,
            StatusGetReturns(
                status: MadeUp.status(), revs: ["skills": Rev(rawValue: "s1")], atPos: 11)),
        to: farEnd)
    // The snapshot, the signal, and the status read's answer.
    #expect(rig.arrivals == [[], [], []])
}
