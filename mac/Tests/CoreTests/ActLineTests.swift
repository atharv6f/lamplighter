// An act's line carries the view's fields with the request id and, when
// confirmed, the confirmation beside them. Only the act runner's files may
// send one.

@testable import Core
import Foundation
import LinkRecords
import TestKit
import Testing

@MainActor @Test(.timeLimit(.minutes(1))) func anActCarriesItsRequestIdBesideTheViewsFields() async
{
    let rig = LoaderRig(capabilities: ["link", "sessions"])
    let farEnd = await rig.connect()
    let params = SessionRenameParams(session: SessionId(rawValue: "made-up-session"), name: "Trip")
    async let answer = rig.client.sendAct(
        Calls.sessionRename, params, request: RequestId(rawValue: "made-up-request"),
        confirm: nil
    ) { _ in }
    let sent = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(sent), SessionRenameReturns(atPos: 4)))
    _ = await answer
    #expect(sent["method"] == .string("session.rename"))
    #expect(
        sent["params"]
            == .object([
                "session": .string("made-up-session"), "name": .string("Trip"),
                "request_id": .string("made-up-request"),
            ]))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aConfirmedActCarriesItsConfirmation() async {
    let rig = LoaderRig(capabilities: ["link", "sessions"])
    let farEnd = await rig.connect()
    let params = SessionRenameParams(session: SessionId(rawValue: "made-up-session"))
    async let answer = rig.client.sendAct(
        Calls.sessionRename, params, request: RequestId(rawValue: "made-up-request"),
        confirm: Confirm(challenge: ChallengeId(rawValue: "made-up-challenge"))
    ) { _ in }
    let sent = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(sent), SessionRenameReturns(atPos: 4)))
    _ = await answer
    guard case .object(let fields) = sent["params"] else {
        Issue.record("no params")
        return
    }
    #expect(fields["request_id"] == .string("made-up-request"))
    #expect(fields["confirm"] == .object(["challenge": .string("made-up-challenge")]))
}

@Test func onlyTheActRunnersFilesNameTheFunctionForActs() throws {
    var senders: Set<String> = []
    for target in try targetFolders() {
        // The whole word, since AppKit's `sendAction(on:)` holds the name.
        for file in swiftFiles(of: target)
        where try source(of: file).range(of: #"\bsendAct\b"#, options: .regularExpression) != nil {
            senders.insert(file)
        }
    }
    #expect(!senders.isEmpty)
    #expect(senders.allSatisfy { $0.hasPrefix("Core/Acts/") }, "\(senders.sorted())")
}
