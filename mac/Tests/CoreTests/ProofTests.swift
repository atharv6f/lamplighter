// Proofs through the act runner: each kind of proof and where it travels,
// a cancel and a Mac that cannot, the four ways a prompt is taken back, and
// how long a proof is held.

import Core
import Foundation
import LinkRecords
import Ports
import TestKit
import Testing

private let presenceAsk = ProofAsk(pick: .presence, signing: nil, reason: "Rename the chat")

extension ActRig {
    /// Presses rename and answers with a strong challenge. Gives the far end
    /// and the line that was sent.
    func confirmingStrong(
        _ control: ActControl<SessionRenameParams, SessionRenameReturns>
    ) async -> (PipeFarEnd, [String: Json]) {
        let farEnd = await link.connect()
        async let pressed: Void = control.press(renameParams)
        let first = await sentCall(farEnd)
        await farEnd.write(
            refusalLine(
                callNumber(first),
                madeUpRefusal(
                    "confirmation_needed", kind: .needsUser, challenge: madeUpChallenge(.strong))))
        await pressed
        return (farEnd, first)
    }

    func presenceAsks() async {
        while !(await presence.isAsking), !Task.isCancelled {
            await Task.yield()
        }
    }
}

/// Whether a task the test started has ended.
@MainActor private final class Finished {
    var done = false
}

private func confirmField(_ line: [String: Json]) -> Json? {
    guard case .object(let params) = line["params"] else { return nil }
    return params["confirm"]
}

private let touchProof: Json = .object([
    "challenge": .string("made-up-challenge"),
    "proof": .object(["kind": .string("presence"), "by": .string("touch_id")]),
])

@MainActor @Test(.timeLimit(.minutes(1))) func touchIdConfirmsAStrongChallengeWithTheSameId() async
{
    let rig = ActRig(presence: ScriptedPresence(answers: [.confirmedByTouchID]))
    let control = rig.rename()
    let (farEnd, first) = await rig.confirmingStrong(control)
    async let confirmed: Void = control.confirm(proving: presenceAsk)
    let second = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(second), renamed))
    await confirmed
    #expect(control.state == .done)
    #expect(requestId(second) == requestId(first))
    #expect(confirmField(second) == touchProof)
    #expect(await rig.presence.reasons == ["Rename the chat"])
}

@MainActor @Test(.timeLimit(.minutes(1))) func theMacsPasswordIsSaidAsSuch() async {
    let rig = ActRig(presence: ScriptedPresence(answers: [.confirmedByPassword]))
    let control = rig.rename()
    let (farEnd, _) = await rig.confirmingStrong(control)
    async let confirmed: Void = control.confirm(proving: presenceAsk)
    let second = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(second), renamed))
    await confirmed
    guard case .object(let confirm) = confirmField(second) else {
        Issue.record("no confirm")
        return
    }
    #expect(
        confirm["proof"] == .object(["kind": .string("presence"), "by": .string("mac_password")]))
}

@MainActor @Test(.timeLimit(.minutes(1))) func thisMacsKeySignsTheServicesTextExactly() async {
    let keys = KeysInMemory()
    guard case .made(let key) = await keys.makeKey() else {
        Issue.record("no key")
        return
    }
    let rig = ActRig(keys: keys)
    let control = rig.rename()
    let (farEnd, _) = await rig.confirmingStrong(control)
    let ask = ProofAsk(pick: .signature(key: key.id), signing: "made-up text", reason: "Rename")
    async let confirmed: Void = control.confirm(proving: ask)
    let second = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(second), renamed))
    await confirmed
    let signature = Data(Array("\(key.id):made-up text".utf8)).base64EncodedString()
    #expect(
        confirmField(second)
            == .object([
                "challenge": .string("made-up-challenge"),
                "proof": .object([
                    "kind": .string("signature"), "key": .string(key.id),
                    "signature": .string(signature),
                ]),
            ]))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCancelledOrImpossibleProofSendsNothing() async {
    for answer in [PresenceAnswer.cancelled, .notPossible] {
        let rig = ActRig(presence: ScriptedPresence(answers: [answer]))
        let control = rig.rename()
        let (farEnd, _) = await rig.confirmingStrong(control)
        await control.confirm(proving: presenceAsk)
        #expect(control.state == .confirming(madeUpChallenge(.strong)))
        #expect(control.proofNotPossible == (answer == .notPossible))
        #expect(await rig.link.nextIsOnlyARead(farEnd))
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPickWithNoProofThisMacCanGiveSendsNothing() async {
    for pick in [ProofPick.needsThisMacsKey, .cannotConfirmHere] {
        let rig = ActRig()
        let control = rig.rename()
        let (farEnd, _) = await rig.confirmingStrong(control)
        await control.confirm(proving: ProofAsk(pick: pick, signing: nil, reason: "Rename"))
        #expect(control.proofNotPossible)
        #expect(await rig.link.nextIsOnlyARead(farEnd))
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func eachOfTheFourTakesThePromptBack() async {
    let ways:
        [(
            ActEnd,
            @MainActor (ActRig, ActControl<SessionRenameParams, SessionRenameReturns>) -> Void
        )] = [
            (.linkDropped, { rig, _ in rig.sendSwitch.mayBeSent = false }),
            (.ranOut, { rig, _ in rig.clock.advance(by: 60) }),
            (.recordChanged, { _, control in control.recordChanged() }),
            (.left, { _, control in control.leave() }),
        ]
    for (ending, takeBack) in ways {
        let rig = ActRig()
        let control = rig.rename()
        let (farEnd, _) = await rig.confirmingStrong(control)
        let finished = Finished()
        Task {
            await control.confirm(proving: presenceAsk)
            finished.done = true
        }
        await rig.presenceAsks()
        while rig.clock.waitCount == 0, !Task.isCancelled {
            await Task.yield()
        }
        takeBack(rig, control)
        // Not the task's value: it is not cancelled with the test, so a
        // prompt never taken back would hold the whole run past its time
        // limit. Cancelling the task instead would end the prompt for it.
        while !finished.done, !Task.isCancelled {
            await Task.yield()
        }
        #expect(control.state == .ended(ending), "\(ending)")
        while await rig.presence.isAsking, !Task.isCancelled {
            await Task.yield()
        }
        rig.sendSwitch.mayBeSent = true
        #expect(await rig.link.nextIsOnlyARead(farEnd), "\(ending)")
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aStrongQuestionsProofTravelsInItsParams() async {
    let rig = ActRig(presence: ScriptedPresence(answers: [.confirmedByTouchID]))
    let farEnd = await rig.link.connect()
    let control = rig.rename()
    async let pressed: Void = control.press(
        proving: presenceAsk, until: Time(Date(timeIntervalSince1970: 1_796_854_564))
    ) { proof in
        // The rename's name stands in for a param that carries the proof.
        guard case .presence(let presence) = proof else { return renameParams }
        return SessionRenameParams(session: renameParams.session, name: presence.by)
    }
    let sent = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(sent), renamed))
    await pressed
    #expect(control.state == .done)
    guard case .object(let params) = sent["params"] else {
        Issue.record("no params")
        return
    }
    #expect(params["name"] == .string("touch_id"))
    #expect(params["confirm"] == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theOneRepeatMayCarryTheProof() async {
    let rig = ActRig(presence: ScriptedPresence(answers: [.confirmedByTouchID]))
    let control = rig.rename()
    let (farEnd, _) = await rig.confirmingStrong(control)
    async let confirmed: Void = control.confirm(proving: presenceAsk)
    _ = await sentCall(farEnd)
    rig.sendSwitch.mayBeSent = false
    await farEnd.close()
    await confirmed
    let back = await rig.linkBack()
    let repeated = await sentCall(back)
    #expect(confirmField(repeated) == touchProof)
}

@MainActor @Test(.timeLimit(.minutes(1))) func tryAgainAfterTheProofIsGoneSendsNoConfirm() async {
    for sleeps in [false, true] {
        let rig = ActRig(presence: ScriptedPresence(answers: [.confirmedByTouchID]))
        let control = rig.rename()
        let (farEnd, first) = await rig.confirmingStrong(control)
        async let confirmed: Void = control.confirm(proving: presenceAsk)
        _ = await sentCall(farEnd)
        rig.sendSwitch.mayBeSent = false
        await farEnd.close()
        await confirmed
        if sleeps {
            rig.runner.macWillSleep()
        } else {
            while rig.clock.waitCount < 2, !Task.isCancelled {
                await Task.yield()
            }
            rig.clock.advance(by: Limits.proofHeldSeconds)
        }
        let back = await rig.linkBack()
        #expect(await rig.link.nextIsOnlyARead(back))
        async let tried: Void = control.tryAgain()
        let again = await sentCall(back)
        await back.write(resultLine(callNumber(again), renamed))
        await tried
        #expect(requestId(again) == requestId(first), "\(sleeps)")
        #expect(confirmField(again) == nil, "\(sleeps)")
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aQuestionWhoseProofIsGoneOffersOnlySeeWhatWasSaved()
    async
{
    let rig = ActRig(presence: ScriptedPresence(answers: [.confirmedByTouchID]))
    let farEnd = await rig.link.connect()
    let control = rig.rename()
    async let pressed: Void = control.press(
        proving: presenceAsk, until: Time(Date(timeIntervalSince1970: 1_796_854_564))
    ) { _ in renameParams }
    _ = await sentCall(farEnd)
    rig.sendSwitch.mayBeSent = false
    await farEnd.close()
    await pressed
    #expect(control.canTryAgain)
    rig.runner.macWillSleep()
    #expect(!control.canTryAgain)
    let back = await rig.linkBack()
    await control.tryAgain()
    #expect(control.state == .notConfirmed)
    #expect(await rig.link.nextIsOnlyARead(back))
    control.seeWhatWasSaved()
    #expect(control.state == .ended(.forgotten))
}
