// The one turn to wait for the owner's finger: who has it, that it never
// slides to another card under the finger, and that it stands back for a
// prompt of macOS's.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

/// A turn on a finger the test plays, on a clock moved by hand.
@MainActor private final class TurnRig {
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let turn: FingerTurn

    init() {
        turn = FingerTurn(finger: ScriptedFinger(), clock: clock)
    }
}

private func question(_ id: String, at time: String = "2026-12-09T22:14:00Z") -> Question {
    MadeUp.question(id, session: "made-up-session", with: ["at": .string(time)])
}

private let first = question("first")
private let second = question("second", at: "2026-12-09T22:14:30Z")

@MainActor @Test func aFreeTurnGoesToTheQuestionAskedLast() async {
    let rig = TurnRig()
    rig.turn.isReady(second)
    #expect(rig.turn.holder == second.id)
    rig.turn.isNotReady(second.id)
    rig.clock.advance(by: Limits.secondTouchSeconds)
    // Both come up together, the older one first.
    rig.turn.isReady(first)
    #expect(rig.turn.holder == first.id)
}

@MainActor @Test func aCardThatComesUpDoesNotTakeTheTurn() {
    let rig = TurnRig()
    rig.turn.isReady(first)
    rig.turn.isReady(second)
    #expect(rig.turn.holder == first.id)
}

@MainActor @Test func aCardThatOnlyMovedGoesOnWaiting() {
    let rig = TurnRig()
    rig.turn.isReady(first)
    rig.turn.isNotReady(first.id)
    #expect(rig.turn.holder == nil)
    rig.turn.isReady(first)
    #expect(rig.turn.holder == first.id)
}

@MainActor @Test func theTurnDoesNotSlideToAnotherCardUnderTheFinger() {
    let rig = TurnRig()
    let third = question("third")
    rig.turn.isReady(first)
    rig.turn.isReady(second)
    rig.turn.isNotReady(first.id)
    #expect(rig.turn.holder == nil, "A card that was there took the turn")
    rig.turn.isReady(third)
    #expect(rig.turn.holder == nil, "A card that came at once took the turn")
    rig.turn.clicked(second.id)
    #expect(rig.turn.holder == second.id)
}

@MainActor @Test func aCardThatComesLaterWaitsByItself() {
    let rig = TurnRig()
    rig.turn.isReady(first)
    rig.turn.isNotReady(first.id)
    rig.clock.advance(by: Limits.secondTouchSeconds)
    rig.turn.isReady(second)
    #expect(rig.turn.holder == second.id)
}

@MainActor @Test func aClickTakesTheTurnFromAnotherCard() {
    let rig = TurnRig()
    rig.turn.isReady(first)
    rig.turn.isReady(second)
    rig.turn.clicked(second.id)
    #expect(rig.turn.holder == second.id)
    // A click on a card that takes no yes now gives it nothing.
    rig.turn.isNotReady(second.id)
    rig.turn.clicked(second.id)
    #expect(rig.turn.holder == nil)
}

@MainActor @Test func whetherACardCanWaitIsAskedOfTheMac() async {
    let without = FingerTurn(
        finger: ScriptedFinger(possible: false), clock: HandClock(startingAt: Date()))
    #expect(!without.isPossible)
    await without.look()
    #expect(!without.isPossible)
    let rig = TurnRig()
    #expect(!rig.turn.isPossible)
    await rig.turn.look()
    #expect(rig.turn.isPossible)
}
