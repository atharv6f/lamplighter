// What the owner can press under a run that did not end well: "Carry on"
// sends one message of the control's own words, "Leave it" sends nothing
// and takes the controls away, and at the day's cap the run can be done
// again with only the model on this Mac.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private let chat = SessionId(rawValue: "s1")
private let run = RunId(rawValue: "r1")

/// An open chat on a source whose service the test plays, its store
/// holding a run stopped by the owner, or at the day's cap.
@MainActor private final class EndingRig {
    let transport = PipeTransport(listeningOn: [loaderSocket])
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let source: Source
    let chat: OpenChat

    init(ended: String) throws {
        source = Source(
            role: LinkRole(rawValue: "service"), transport: transport, clock: clock,
            log: LogList(), appVersion: "0.0.1")
        let runner = ActRunner(
            client: source.client, ids: CountingIds(), clock: clock, log: LogList(),
            presence: ScriptedPresence(), signer: KeysInMemory(), maySend: { _ in true })
        let store = source.store
        store.applyRead(SessionGetReturns(session: try chatRecord(sessionJSON()), atPos: 100))
        _ = store.openTimeline(of: SessionId(rawValue: "s1"))
        store.applyNewestPage(
            SessionTimelineReturns(
                items: [try chatRecord(messageJSON("m1", "A made-up ask"))],
                runs: [try chatRecord(runJSON(fields: ended))], earlier: nil, atPos: 100),
            of: SessionId(rawValue: "s1"))
        chat = OpenChat(session: SessionId(rawValue: "s1"), source: source, acts: runner)
    }

    /// Connects, answering the hello, and gives the far end.
    func connect() async -> PipeFarEnd {
        async let connecting = source.client.connect(path: loaderSocket)
        let farEnd = await transport.nextFarEnd()
        let hello = await sentCall(farEnd)
        await farEnd.write(
            resultLine(
                callNumber(hello),
                LinkHelloReturns(
                    protocol: 1, minor: 0, role: LinkRole(rawValue: "service"),
                    capabilities: ["link", "sessions"],
                    limits: LinkLimits(frameBytes: 1_048_576, page: 200, textChars: 16_000),
                    owner: OwnerFacts(phonePaired: false), proofs: [], codeRevision: "made-up")))
        _ = await connecting
        return farEnd
    }

    /// The ending's controls under the run, as the page draws them.
    var ending: EndingChoices? {
        guard case .shown(let state) = chat.page else { return nil }
        for row in state.rows {
            if case .notice(let notice) = row, let ending = notice.ending { return ending }
        }
        return nil
    }

    /// Whether the next line the client sends is a read made now, so
    /// nothing was sent before it.
    func nextIsOnlyARead(_ farEnd: PipeFarEnd) async -> Bool {
        let params = SessionGetParams(session: SessionId(rawValue: "x"))
        async let read = source.client.read(Calls.sessionGet, params) { _ in }
        let call = await sentCall(farEnd)
        await farEnd.write(
            resultLine(
                callNumber(call), SessionGetReturns(session: MadeUp.session("x"), atPos: 1)))
        _ = await read
        return call["method"] == .string("session.get")
    }
}

private let stopped = #"""
    "state": "ended", "reason": "cancelled", "differs": false, "changes": 14, "can_undo": true,
    "ended_at": "2026-12-09T22:15:45Z",
    "detail": {"text": "Stopped at step 15, when you said stop.", "source": "harness",
               "unseen": [], "cut": false}
    """#

private let atTheCap = #"""
    "state": "ended", "reason": "limit", "differs": false, "changes": 0, "can_undo": false,
    "ended_at": "2026-12-09T22:15:45Z",
    "limit": {"limit": "day_dollars", "used": 3000000, "allowed": 3000000,
              "resets_at": "2026-12-10T00:00:00Z"},
    "detail": {"text": "Stopped before its next model call.", "source": "harness",
               "unseen": [], "cut": false}
    """#

/// The params of a line the client sent.
private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

@MainActor @Test(.timeLimit(.minutes(1))) func carryOnSendsOneMessageOfTheControlsWords()
    async throws
{
    let rig = try EndingRig(ended: stopped)
    let farEnd = await rig.connect()
    #expect(rig.ending == .stopped(run, undo: 14))
    async let carried: Void = rig.chat.carryOn()
    let send = await sentCall(farEnd)
    #expect(send["method"] == .string("session.send"))
    #expect(params(send)["text"] == .string("Carry on."))
    await farEnd.write(
        resultLine(
            callNumber(send),
            SessionSendReturns(message: ItemId(rawValue: "m2"), kept: false, atPos: 101)))
    await carried
    // One message, and nothing after it.
    #expect(await rig.nextIsOnlyARead(farEnd))
    #expect(rig.chat.draft == "")
}

@MainActor @Test(.timeLimit(.minutes(1))) func leaveItSendsNothingAndTakesTheControlsAway()
    async throws
{
    let rig = try EndingRig(ended: stopped)
    let farEnd = await rig.connect()
    rig.chat.leave(run)
    #expect(rig.ending == nil)
    #expect(await rig.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func atTheCapTheRunIsDoneAgainOnThisMacOnly()
    async throws
{
    let rig = try EndingRig(ended: atTheCap)
    let farEnd = await rig.connect()
    #expect(rig.ending == .capReached(run))
    async let again: Void = rig.chat.carryOnOnThisMac(run)
    let call = await sentCall(farEnd)
    #expect(call["method"] == .string("run.again"))
    #expect(params(call)["run"] == .string("r1"))
    #expect(params(call)["on_this_mac"] == .bool(true))
    await farEnd.write(resultLine(callNumber(call), RunAgainReturns(session: chat, atPos: 101)))
    await again
    #expect(rig.chat.carryOnHere?.state == .done)
}
