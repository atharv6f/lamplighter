// The link client: the hello, a read applied before its caller resumes, no
// answer, a late answer, and the lines that end a connection.

import Core
import Foundation
import LinkRecords
import Ports
import TestKit
import Testing

private let socket = "/made-up/service.sock"
private let start = Date(timeIntervalSince1970: 1_796_854_504)

/// The recorded conversation of that name, from the backend's folder.
private func recording(_ name: String) throws -> String {
    let file = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent()
        .appendingPathComponent("tests/owner_link/conversations/\(name).jsonl")
    return try String(contentsOf: file, encoding: .utf8)
}

/// A hello's answer line, for the role given.
private func helloAnswer(id: Int = 1, role: String = "service") -> String {
    #"{"jsonrpc":"2.0","id":\#(id),"result":{"protocol":1,"minor":0,"role":"\#(role)","capabilities":["link"],"limits":{"frame_bytes":4096,"page":200,"text_chars":16000},"owner":{"zone":null,"phone_paired":false},"proofs":["presence"],"code_revision":"made-up"}}"#
}

private func statusAnswer(id: Int) -> String {
    #"{"jsonrpc":"2.0","id":\#(id),"result":{"status":{"state":"serving","now":"2026-12-09T22:15:04Z","up_since":"2026-12-09T22:15:04Z","working":[],"asking":[],"today":{"day":"2026-12-09","resets_at":"2026-12-09T23:59:59Z","spent":0,"cap":1,"unpriced_calls":0,"runs":0,"cap_runs":1},"phone":{"set_up":false,"from_others":0},"heartbeat":{"set_up":false},"programs":[],"next_jobs":[],"results_waiting":0,"keep_here":false},"revs":{},"at_pos":0}}"#
}

/// A client on a pipe, with the far end, the clock and the log a test drives.
@MainActor private struct Rig {
    let store = Store()
    let transport = PipeTransport(listeningOn: [socket])
    let clock = HandClock(startingAt: start)
    let log = LogList()
    let client: LinkClient

    init() {
        client = LinkClient(
            store: store, transport: transport, clock: clock, log: log,
            role: LinkRole(rawValue: "service"), appVersion: "0.0.1")
    }

    /// Connects, answering the hello, and gives the far end.
    func linked() async -> PipeFarEnd {
        async let connecting = client.connect(path: socket)
        let farEnd = await transport.nextFarEnd()
        _ = await farEnd.readLine()
        await farEnd.write(Array((helloAnswer() + "\n").utf8))
        #expect(await connecting == .linked)
        return farEnd
    }

    func readStatus() async -> CallAnswer<StatusGetReturns> {
        await client.read(Calls.statusGet, StatusGetParams()) { store.applyRead($0) }
    }

    /// Moves the clock once the client waits on it.
    func pass(_ seconds: Double) async {
        while clock.waitCount == 0 {
            await Task.yield()
        }
        clock.advance(by: seconds)
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func theFirstRecordedCallIsSentAndAppliedAsRecorded()
    async throws
{
    let transport = ReplayTransport(recording: try recording("first_call"))
    let store = Store()
    let client = LinkClient(
        store: store, transport: transport, clock: HandClock(startingAt: start), log: LogList(),
        role: LinkRole(rawValue: "service"), appVersion: "0.0.1")
    #expect(await client.connect(path: socket) == .linked)
    #expect(store.facts?.offers("link") == true)
    let answer = await client.read(Calls.statusGet, StatusGetParams()) { store.applyRead($0) }
    guard case .answered(let status) = answer else {
        Issue.record("status.get was not answered")
        return
    }
    // The store held the answer before the read returned.
    #expect(store.status == status.status)
    #expect(await transport.differences == [])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aVersionRefusalIsSaidWithItsOwnMessage() async {
    let rig = Rig()
    async let connecting = rig.client.connect(path: socket)
    let farEnd = await rig.transport.nextFarEnd()
    _ = await farEnd.readLine()
    let refusal =
        #"{"jsonrpc":"2.0","id":1,"error":{"code":-32000,"message":"m","data":{"kind":"invalid_input","effect":"none","reason":"version_not_spoken","message":{"text":"Update the client.","source":"harness","unseen":[],"cut":false}}}}"#
    await farEnd.write(Array((refusal + "\n").utf8))
    guard case .versionNotSpoken(let message) = await connecting else {
        Issue.record("The refusal was not said")
        return
    }
    #expect(message.text == "Update the client.")
    #expect(await farEnd.readLine() == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aServiceOfAnotherRoleIsLeft() async {
    let rig = Rig()
    async let connecting = rig.client.connect(path: socket)
    let farEnd = await rig.transport.nextFarEnd()
    _ = await farEnd.readLine()
    await farEnd.write(Array((helloAnswer(role: "trial") + "\n").utf8))
    #expect(await connecting == .wrongRole(LinkRole(rawValue: "trial")))
    #expect(rig.store.facts == nil)
    #expect(await farEnd.readLine() == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func helloWithNoAnswerInFiveSecondsIsNoAnswer() async {
    let rig = Rig()
    async let connecting = rig.client.connect(path: socket)
    _ = await rig.transport.nextFarEnd()
    await rig.pass(5)
    #expect(await connecting == .noAnswer)
    #expect(rig.client.isConnected == false)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aConnectionThatClosesBeforeHelloIsNoAnswer() async {
    let rig = Rig()
    async let connecting = rig.client.connect(path: socket)
    let farEnd = await rig.transport.nextFarEnd()
    await farEnd.close()
    #expect(await connecting == .noAnswer)
    #expect(await rig.client.connect(path: "/made-up/nothing.sock") == .notOpened)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aReadWithNoAnswerFailsAndItsLateAnswerIsStillApplied()
    async
{
    let rig = Rig()
    let farEnd = await rig.linked()
    async let reading = rig.readStatus()
    _ = await farEnd.readLine()
    await rig.pass(30)
    guard case .noAnswer = await reading else {
        Issue.record("The read did not fail by itself")
        return
    }
    #expect(rig.client.isConnected)
    await farEnd.write(Array((statusAnswer(id: 2) + "\n").utf8))
    // A second read's answer comes after the late one, so once it is in, the
    // late one was taken too.
    async let second = rig.readStatus()
    _ = await farEnd.readLine()
    await farEnd.write(Array((statusAnswer(id: 3) + "\n").utf8))
    _ = await second
    #expect(rig.store.status?.state == ServiceState(rawValue: "serving"))
}

@MainActor @Test(.timeLimit(.minutes(1))) func anAnswerNoCallHadIsABreach() async {
    let rig = Rig()
    let farEnd = await rig.linked()
    async let reading = rig.readStatus()
    _ = await farEnd.readLine()
    async let ending = rig.client.waitForEnd()
    await farEnd.write(Array((statusAnswer(id: 9) + "\n").utf8))
    #expect(await ending == .breach)
    guard case .noAnswer = await reading else {
        Issue.record("The waiting read was not ended")
        return
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aLineThatIsNotAnObjectIsABreach() async {
    let rig = Rig()
    let farEnd = await rig.linked()
    async let ending = rig.client.waitForEnd()
    await farEnd.write(Array("[1, 2]\n".utf8))
    #expect(await ending == .breach)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aLineLongerThanTheHellosLimitEndsTheConnection()
    async
{
    let rig = Rig()
    let farEnd = await rig.linked()
    async let ending = rig.client.waitForEnd()
    // The hello in these tests allows 4,096 bytes.
    await farEnd.write([UInt8](repeating: 32, count: 4097))
    #expect(await ending == .lineTooLong)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aReadThatDoesNotReadFailsAloneAndIsLoggedWithoutValues()
    async
{
    let rig = Rig()
    let farEnd = await rig.linked()
    async let reading = rig.readStatus()
    _ = await farEnd.readLine()
    await farEnd.write(
        Array(#"{"jsonrpc":"2.0","id":2,"result":{"revs":{},"at_pos":0}}"#.utf8 + [10]))
    guard case .notDecoded = await reading else {
        Issue.record("The read did not fail")
        return
    }
    #expect(rig.client.isConnected)
    #expect(
        rig.log.events == [
            LogEvent("link_opened"),
            LogEvent(
                "answer_not_decoded",
                [LogField("call", .word("status.get")), LogField("fault", .word("missing status"))]),
        ])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusalGivesItsData() async {
    let rig = Rig()
    let farEnd = await rig.linked()
    async let reading = rig.readStatus()
    _ = await farEnd.readLine()
    let refusal =
        #"{"jsonrpc":"2.0","id":2,"error":{"code":-32000,"message":"m","data":{"kind":"unavailable","effect":"none","reason":"not_ready","message":{"text":"made-up","source":"harness","unseen":[],"cut":false}}}}"#
    await farEnd.write(Array((refusal + "\n").utf8))
    guard case .refused(let data) = await reading else {
        Issue.record("The refusal was not given")
        return
    }
    #expect(data.reason == "not_ready")
}

@Test func everyRecordedServiceLineReads() throws {
    let folder = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent()
        .appendingPathComponent("tests/owner_link/conversations")
    let names = try FileManager.default.contentsOfDirectory(atPath: folder.path)
        .filter { $0.hasSuffix(".jsonl") }
    #expect(!names.isEmpty)
    var read = 0
    for name in names {
        read += try readEveryServiceLine(of: String(name.dropLast(6)))
    }
    #expect(read > 0)
}

/// Reads each service line of a recording as its call's answer or a refusal,
/// for the calls this app makes, and gives how many it read.
private func readEveryServiceLine(of name: String) throws -> Int {
    var methods: [Int: String] = [:]
    var read = 0
    for text in try recording(name).split(whereSeparator: \.isNewline) {
        let object = try JSONDecoder().decode([String: Json].self, from: Data(text.utf8))
        guard case .object(let line) = object["line"], case .int(let id) = line["id"] else {
            continue
        }
        if object["from"] == .string("client"), case .string(let method) = line["method"] {
            methods[id] = method
            continue
        }
        let data = try JSONEncoder().encode(Json.object(line))
        if line["error"] != nil {
            _ = try JSONDecoder().decode(RefusalLine.self, from: data)
        } else if methods[id] == "link.hello" {
            _ = try JSONDecoder().decode(ResultLine<LinkHelloReturns>.self, from: data)
        } else if methods[id] == "status.get" {
            _ = try JSONDecoder().decode(ResultLine<StatusGetReturns>.self, from: data)
        } else {
            // A call this app does not make yet. Its line is read when it does.
            continue
        }
        read += 1
    }
    return read
}

private struct ResultLine<Returns: Decodable>: Decodable {
    let result: Returns
}

private struct RefusalLine: Decodable {
    struct Refusal: Decodable { let data: ErrorData }
    let error: Refusal
}
