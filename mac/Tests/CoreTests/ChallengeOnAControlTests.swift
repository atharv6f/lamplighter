// A challenge on a control: the control holds the challenge's card until the
// act ends, keeps the same card when a proof is not given, and its
// confirming press goes only once the card takes it, as a press or after
// the proof the card found.

import Core
import Foundation
import LinkRecords
import Ports
import TestKit
import Testing

/// A strong challenge that takes Touch ID or the Mac's password.
private let strongByPresence = Challenge(
    id: ChallengeId(rawValue: "made-up-strong"), level: .strong, why: .cannotUndo,
    statement: [MarkedText(text: "Rename the chat", source: .harness, unseen: [], cut: false)],
    accepts: [.presence], expiresAt: Time(Date(timeIntervalSince1970: 1_796_854_564)))

extension ActRig {
    /// Presses rename and answers with the challenge. Gives the far end.
    func challenged(
        _ control: ActControl<SessionRenameParams, SessionRenameReturns>,
        with challenge: Challenge
    ) async -> PipeFarEnd {
        let farEnd = await link.connect()
        async let pressed: Void = control.press(renameParams)
        let first = await sentCall(farEnd)
        await farEnd.write(
            refusalLine(
                callNumber(first),
                madeUpRefusal("confirmation_needed", kind: .needsUser, challenge: challenge)))
        await pressed
        return farEnd
    }

    /// Lets the card's second pass, while the challenge's own wait runs.
    func arm(_ card: ChallengeCard) async {
        let before = clock.waitCount
        card.armed.appeared()
        while clock.waitCount == before, !Task.isCancelled {
            await Task.yield()
        }
        clock.advance(by: Limits.armedAfterSeconds)
        while !card.armed.isArmed, !Task.isCancelled {
            await Task.yield()
        }
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aControlHoldsItsChallengesCardUntilItEnds() async {
    let rig = ActRig()
    let control = rig.rename()
    #expect(control.card == nil)
    _ = await rig.challenged(control, with: madeUpChallenge(.press))
    #expect(control.card?.challenge == madeUpChallenge(.press))
    control.cancel()
    #expect(control.card == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theCardsConfirmingPressWaitsForItsSecond() async {
    let rig = ActRig()
    let control = rig.rename()
    let farEnd = await rig.challenged(control, with: madeUpChallenge(.press))
    await control.pressConfirming()
    #expect(control.state == .confirming(madeUpChallenge(.press)))
    #expect(await rig.link.nextIsOnlyARead(farEnd))
    guard let card = control.card else {
        Issue.record("no card")
        return
    }
    await rig.arm(card)
    async let confirmed: Void = control.pressConfirming()
    let second = await sentCall(farEnd)
    guard case .object(let params) = second["params"] else {
        Issue.record("no params")
        return
    }
    #expect(params["confirm"] == .object(["challenge": .string("made-up-challenge")]))
    await farEnd.write(resultLine(callNumber(second), renamed))
    await confirmed
    #expect(control.state == .done)
    #expect(control.card == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aStrongCardAsksForTheProofItFound() async {
    let rig = ActRig(presence: ScriptedPresence(answers: [.cancelled, .confirmedByTouchID]))
    let control = rig.rename()
    let farEnd = await rig.challenged(control, with: strongByPresence)
    guard let card = control.card else {
        Issue.record("no card")
        return
    }
    while card.pick == nil, !Task.isCancelled {
        await Task.yield()
    }
    #expect(card.pick == .presence)
    await rig.arm(card)
    // The owner cancels the Mac's prompt: the same card stays, still armed.
    await control.pressConfirming()
    #expect(control.state == .confirming(strongByPresence))
    #expect(control.card === card)
    async let confirmed: Void = control.pressConfirming()
    let second = await sentCall(farEnd)
    guard case .object(let params) = second["params"],
        case .object(let confirm)? = params["confirm"]
    else {
        Issue.record("no confirmation")
        return
    }
    #expect(confirm["proof"] == .object(["kind": .string("presence"), "by": .string("touch_id")]))
    await farEnd.write(resultLine(callNumber(second), renamed))
    await confirmed
    #expect(control.state == .done)
    #expect(await rig.presence.reasons == ["Rename the chat", "Rename the chat"])
}
