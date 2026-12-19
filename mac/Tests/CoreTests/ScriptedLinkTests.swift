// The scripted link plays a fixture's service: the hello with the role of a
// trial copy, the snapshot, the reads from the fixture's reads and records,
// and each act from its acts, in order, with the stream after it.

import Core
import Foundation
import LinkRecords
import Ports
import TestKit
import Testing

private func json(_ value: some Encodable) -> String {
    String(decoding: (try? JSONEncoder().encode(value)) ?? Data(), as: UTF8.self)
}

private let hello = LinkHelloReturns(
    protocol: 1, minor: 0, role: .service, capabilities: ["link", "watch", "sessions"],
    limits: LinkLimits(frameBytes: 1_048_576, page: 200, textChars: 16_000),
    owner: OwnerFacts(phonePaired: false), proofs: [], codeRevision: "made-up")

private let renamedSession = MadeUp.session("s1", kind: "coding")

/// A fixture with two sessions, a timeline, a read of its own and two acts.
private func madeUpFixture(status: Bool = true) throws -> Fixture {
    let statusPart = status ? #""status": \#(json(MadeUp.status("serving"))),"# : ""
    let changes = WatchChangesParams(
        pos: 2, at: Time(Date(timeIntervalSince1970: 1_796_854_504)),
        changes: [.session(SessionChange(session: renamedSession))])
    let refusal = """
        {"kind": "invalid_input", "effect": "none", "reason": "not_found",
         "message": {"text": "made-up", "source": "harness", "unseen": [], "cut": false}}
        """
    let text = """
        {"screen": "Main", "route": "home", "now": "2026-12-09T14:15:04Z", "source": "trial",
         "watcher": "serving", "hello": \(json(hello)),
         "records": {\(statusPart)
           "sessions": [\(json(MadeUp.session("s1"))), \(json(MadeUp.session("s2")))],
           "questions": [\(json(MadeUp.question("q1", session: "s1")))],
           "timelines": {"s1": [\(json(MadeUp.messageItem("m1", second: 1)))]}},
         "reads": [{"method": "session.get", "params": {"session": "s2"},
                    "answer": {"error": \(refusal)}}],
         "acts": [
           {"method": "session.rename", "answer": {"result": {"at_pos": 2}},
            "then": [{"method": "watch.changes", "params": \(json(changes))}]},
           {"method": "session.rename", "answer": {"error": \(refusal)}}
         ],
         "app": {"width": 1440, "height": 1012}}
        """
    return try JSONDecoder().decode(Fixture.self, from: Data(text.utf8))
}

@MainActor private final class ScriptedRig {
    let store = Store()
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let client: LinkClient
    let runner: ActRunner

    init(_ fixture: Fixture) {
        client = LinkClient(
            store: store, transport: ScriptedLink(fixture: fixture), clock: clock, log: LogList(),
            role: .trial, appVersion: "0.0.1")
        runner = ActRunner(
            client: client, ids: CountingIds(), clock: clock, log: LogList(),
            presence: ScriptedPresence(), signer: KeysInMemory(), maySend: { _ in true })
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func theHelloIsATrialCopysAndTheStreamCatchesUp()
    async
    throws
{
    let rig = ScriptedRig(try madeUpFixture())
    #expect(await rig.client.connect(path: "/made-up/trial.sock") == .linked)
    #expect(rig.store.facts?.hello.role == .trial)
    #expect(rig.store.facts?.hello.capabilities == hello.capabilities)
    for _ in 0..<1000 where !rig.store.caughtUp {
        try? await Task.sleep(for: .milliseconds(5))
    }
    #expect(rig.store.caughtUp)
    #expect(rig.store.status?.state == .serving)
    #expect(rig.store.openQuestions.keys.map(\.rawValue) == ["q1"])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReadIsAnsweredFromTheRecords() async throws {
    let rig = ScriptedRig(try madeUpFixture())
    _ = await rig.client.connect(path: "/made-up/trial.sock")
    let list = await rig.client.read(Calls.sessionList, SessionListParams()) { _ in }
    guard case .answered(let page) = list else {
        Issue.record("The sessions were not read: \(list)")
        return
    }
    #expect(page.sessions.map(\.id.rawValue) == ["s1", "s2"])
    let timeline = await rig.client.read(
        Calls.sessionTimeline, SessionTimelineParams(session: SessionId(rawValue: "s1"))
    ) { _ in }
    guard case .answered(let items) = timeline else {
        Issue.record("The timeline was not read: \(timeline)")
        return
    }
    #expect(items.items.count == 1)
    let one = await rig.client.read(
        Calls.sessionGet, SessionGetParams(session: SessionId(rawValue: "s1"))
    ) { _ in }
    guard case .answered(let got) = one else {
        Issue.record("The session was not read: \(one)")
        return
    }
    #expect(got.session == MadeUp.session("s1"))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReadOfTheFixturesOwnComesFirst() async throws {
    let rig = ScriptedRig(try madeUpFixture())
    _ = await rig.client.connect(path: "/made-up/trial.sock")
    let answer = await rig.client.read(
        Calls.sessionGet, SessionGetParams(session: SessionId(rawValue: "s2"))
    ) { _ in }
    guard case .refused(let refusal) = answer else {
        Issue.record("The fixture's refusal was not given: \(answer)")
        return
    }
    #expect(refusal.reason == "not_found")
}

@MainActor @Test(.timeLimit(.minutes(1))) func eachActTakesTheNextAnswerAndItsStream() async throws
{
    let rig = ScriptedRig(try madeUpFixture())
    _ = await rig.client.connect(path: "/made-up/trial.sock")
    let control = rig.runner.control(for: Calls.sessionRename)
    let params = SessionRenameParams(session: SessionId(rawValue: "s1"), name: "Trip")
    await control.press(params)
    #expect(control.state == .done)
    for _ in 0..<1000 where rig.store.sessions[SessionId(rawValue: "s1")] != renamedSession {
        try? await Task.sleep(for: .milliseconds(5))
    }
    #expect(rig.store.sessions[SessionId(rawValue: "s1")] == renamedSession)
    await control.press(params)
    guard case .refused = control.state else {
        Issue.record("The second answer was not taken: \(control.state)")
        return
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCallTheFixtureDoesNotAnswerGetsNoAnswer()
    async
    throws
{
    let rig = ScriptedRig(try madeUpFixture())
    _ = await rig.client.connect(path: "/made-up/trial.sock")
    async let answer = rig.client.read(Calls.runGet, RunGetParams(run: RunId(rawValue: "r1"))) {
        _ in
    }
    // The read is sent, and its time counted, before the clock moves.
    for _ in 0..<1000 where rig.clock.waitCount == 0 {
        try? await Task.sleep(for: .milliseconds(5))
    }
    try? await Task.sleep(for: .milliseconds(50))
    rig.clock.advance(by: Limits.callAnswerSeconds)
    guard case .noAnswer = await answer else {
        Issue.record("A call the fixture does not answer was answered")
        return
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func withNoStatusTheStreamDoesNotOpen() async throws {
    let rig = ScriptedRig(try madeUpFixture(status: false))
    async let connecting = rig.client.connect(path: "/made-up/trial.sock")
    // The hello is answered first, and its wait may still be counted for a
    // moment. Only once its facts are in is the wait the open stream's.
    while rig.store.facts == nil || rig.clock.waitCount == 0, !Task.isCancelled {
        try? await Task.sleep(for: .milliseconds(5))
    }
    rig.clock.advance(by: Limits.callAnswerSeconds)
    #expect(await connecting != .linked)
    #expect(rig.store.caughtUp == false)
}

/// A fixture whose one chat holds 450 messages, each of a run of its own.
private func longChatFixture() throws -> Fixture {
    let items = (0..<450).map { number in
        #"{"run": "r\#(number)", "#
            + json(MadeUp.messageItem("m\(number)", second: number))
            .dropFirst()
    }
    let runs = (0..<450).map { json(MadeUp.run("r\($0)", session: "s1")) }
    let text = """
        {"screen": "Chat", "route": "home", "now": "2026-12-09T14:15:04Z", "source": "trial",
         "watcher": "serving", "hello": \(json(hello)),
         "records": {"status": \(json(MadeUp.status("serving"))),
           "sessions": [\(json(MadeUp.session("s1")))],
           "runs": [\(runs.joined(separator: ", "))],
           "timelines": {"s1": [\(items.joined(separator: ", "))]}},
         "app": {"width": 1440, "height": 1012}}
        """
    return try JSONDecoder().decode(Fixture.self, from: Data(text.utf8))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aLongTimelineComesInPagesAsTheServiceCutsThem()
    async throws
{
    let rig = ScriptedRig(try longChatFixture())
    _ = await rig.client.connect(path: "/made-up/trial.sock")
    let session = SessionId(rawValue: "s1")
    var pages: [[String]] = []
    var cursor: Cursor?
    repeat {
        let answer = await rig.client.read(
            Calls.sessionTimeline, SessionTimelineParams(session: session, before: cursor)
        ) { _ in }
        guard case .answered(let page) = answer else {
            Issue.record("A page was not read: \(answer)")
            return
        }
        pages.append(page.items.compactMap(\.idText))
        // Only the runs of the page's own items come with it.
        #expect(page.runs.map(\.id.rawValue) == page.items.compactMap(\.run?.rawValue))
        cursor = page.earlier
    } while cursor != nil && pages.count < 5
    #expect(pages.map(\.count) == [200, 200, 50])
    #expect(pages.first?.last == "m449")
    #expect(pages.last?.first == "m0")

    let around = await rig.client.read(
        Calls.sessionTimeline,
        SessionTimelineParams(session: session, around: ItemId(rawValue: "m10"))
    ) { _ in }
    guard case .answered(let stretch) = around else {
        Issue.record("The stretch was not read: \(around)")
        return
    }
    // Near the start the page is moved in, so it is still full.
    #expect(stretch.items.compactMap(\.idText).first == "m0")
    #expect(stretch.items.count == 200)
    #expect(stretch.earlier == nil)
}
