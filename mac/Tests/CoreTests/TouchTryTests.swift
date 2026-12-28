// The try of Touch ID: a touch, the password in its place, a wait macOS ended,
// and a Mac that can ask for less.

import Foundation
import Ports
import TestKit
import Testing

@testable import Core

@MainActor private final class TryRig {
    let finger: ScriptedFinger
    let presence: ScriptedPresence
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let touch: TouchTry

    init(hasTouchID: Bool = true, passwords: [PresenceAnswer] = []) {
        finger = ScriptedFinger(possible: hasTouchID)
        presence = ScriptedPresence(answers: passwords)
        touch = TouchTry(finger: finger, presence: presence, clock: clock)
    }

    func waits(_ count: Int) async {
        while !Task.isCancelled {
            let begun = await finger.waits
            if begun == count, await finger.isWaiting { return }
            await Task.yield()
        }
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aTouchWorks() async {
    let rig = TryRig()
    async let waited: Void = rig.touch.waitForFinger()
    await rig.waits(1)
    await rig.finger.touch()
    await waited
    #expect(rig.touch.stage == .worked)
    rig.touch.startAgain()
    #expect(rig.touch.stage == .finger)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aWaitTheMacEndedIsBegunAgainAMomentLater() async {
    let rig = TryRig()
    async let waited: Void = rig.touch.waitForFinger()
    await rig.waits(1)
    await rig.finger.end(.cancelled)
    while rig.clock.waitCount == 0, !Task.isCancelled { await Task.yield() }
    #expect(rig.touch.stage == .finger)
    rig.clock.advance(by: 1)
    await rig.waits(2)
    await rig.finger.touch()
    await waited
    #expect(rig.touch.stage == .worked)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aMacWithNoTouchIDAsksForThePassword() async {
    let rig = TryRig(hasTouchID: false, passwords: [.cancelled, .confirmedByPassword])
    await rig.touch.waitForFinger()
    #expect(rig.touch.stage == .passwordOnly)
    await rig.touch.usePassword()
    #expect(rig.touch.stage == .passwordOnly, "the owner closed the box")
    await rig.touch.usePassword()
    #expect(rig.touch.stage == .worked)
    #expect(await rig.presence.reasons == ["check that it's you", "check that it's you"])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aMacThatCanAskForNothingSaysSo() async {
    let rig = TryRig(hasTouchID: false, passwords: [.notPossible])
    await rig.touch.usePassword()
    #expect(rig.touch.stage == .cannotAsk)
    let shown = TouchTry.asksNothing(.finger)
    await shown.usePassword()
    #expect(shown.stage == .cannotAsk)
}
