// Telling the service after a step: at once when the act may go, and when
// the link is down nothing is queued, so only the owner's press tells it.

import Core
import Foundation
import LinkRecords
import Testing

private let took: [UInt8] = Array(
    #"{"secret":{"name":"made_up_secret","set":true,"works":null,"checked_at":null},"at_pos":3}"#
        .utf8)

extension ActRig {
    func telling() -> TellAfterStep<SecretTookParams, SecretTookReturns> {
        TellAfterStep(runner: runner, call: Calls.secretTook)
    }
}

/// The answer to a `secret.took` line.
private func tookLine(_ sent: [String: Json]) -> [UInt8] {
    Array(#"{"jsonrpc":"2.0","id":\#(callNumber(sent)),"result":"#.utf8) + took + Array("}\n".utf8)
}

private func toldName(_ sent: [String: Json]) -> Json? {
    guard case .object(let params) = sent["params"] else { return nil }
    return params["name"]
}

@MainActor @Test(.timeLimit(.minutes(1))) func aStepThatSaidOkTellsTheServiceAtOnce() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let telling = rig.telling()
    async let ended: Void = telling.stepEnded(
        .done([:]), tell: SecretTookParams(name: "made_up_secret"))
    let sent = await sentCall(farEnd)
    #expect(sent["method"] == .string("secret.took"))
    #expect(toldName(sent) == .string("made_up_secret"))
    await farEnd.write(tookLine(sent))
    await ended
    #expect(telling.act.state == .done)
    #expect(!telling.notToldYet)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theLinkDownWhenAStepEndsQueuesNothing() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let telling = rig.telling()
    rig.sendSwitch.mayBeSent = false
    await telling.stepEnded(.done([:]), tell: SecretTookParams(name: "made_up_secret"))
    #expect(telling.notToldYet)
    rig.sendSwitch.mayBeSent = true
    #expect(await rig.link.nextIsOnlyARead(farEnd), "nothing goes by itself once it may")
    #expect(telling.notToldYet)
    async let pressed: Void = telling.tellNow()
    let sent = await sentCall(farEnd)
    #expect(toldName(sent) == .string("made_up_secret"))
    await farEnd.write(tookLine(sent))
    await pressed
    #expect(!telling.notToldYet)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aStepThatDidNotRunTellsNothing() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let telling = rig.telling()
    for refusal in [StepRefusal.couldNotStart, .secretDoesNotFit] {
        await telling.stepEnded(.notRun(refusal), tell: SecretTookParams(name: "made_up_secret"))
    }
    await telling.tellNow()
    #expect(await rig.link.nextIsOnlyARead(farEnd))
    #expect(!telling.notToldYet)
    #expect(telling.act.state == .ready)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aStepEndingWhileItsTellingIsOnItsWayIsHeldForTheOwner() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let telling = rig.telling()
    async let first: Void = telling.stepEnded(
        .done([:]), tell: SecretTookParams(name: "made_up_secret"))
    let sent = await sentCall(farEnd)
    await telling.stepEnded(.done([:]), tell: SecretTookParams(name: "made_up_secret"))
    #expect(telling.notToldYet)
    await farEnd.write(tookLine(sent))
    await first
    #expect(telling.notToldYet, "the second step is still not told")
    #expect(await rig.link.nextIsOnlyARead(farEnd))
    async let pressed: Void = telling.tellNow()
    let second = await sentCall(farEnd)
    #expect(toldName(second) == .string("made_up_secret"))
    await farEnd.write(tookLine(second))
    await pressed
    #expect(!telling.notToldYet)
}
