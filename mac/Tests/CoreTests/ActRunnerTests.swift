// The act runner at the levels `none` and `press`: a press sends once with
// a new request id, each answer moves the act to its state, nothing is sent
// with the link down, and a challenge is confirmed, cancelled, left or runs
// out.

import Core
import Foundation
import LinkRecords
import Ports
import TestKit
import Testing

@MainActor @Test(.timeLimit(.minutes(1))) func aPressSendsTheActOnceAndEndsDoneWithTheResult() async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let control = rig.rename()
    async let pressed: Void = control.press(renameParams)
    let sent = await sentCall(farEnd)
    #expect(control.state == .sending)
    await farEnd.write(resultLine(callNumber(sent), renamed))
    await pressed
    #expect(control.state == .done)
    #expect(control.result == renamed)
    #expect(requestId(sent) == .string("made-up-id-1"))
}

@MainActor @Test(.timeLimit(.minutes(1))) func withTheLinkDownAPressSendsNothingAndKeepsNothing()
    async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    rig.sendSwitch.mayBeSent = false
    let control = rig.rename()
    await control.press(renameParams)
    #expect(control.state == .ended(.notSent))
    rig.sendSwitch.mayBeSent = true
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPressWithNoConnectionSendsNothingAndKeepsNothing()
    async
{
    let rig = ActRig()
    let control = rig.rename()
    await control.press(renameParams)
    #expect(control.state == .ended(.notSent))
    let farEnd = await rig.link.connect()
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSecondPressWhileTheActIsOnItsWayIsNotTaken() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let control = rig.rename()
    async let pressed: Void = control.press(renameParams)
    let sent = await sentCall(farEnd)
    await control.press(renameParams)
    await farEnd.write(resultLine(callNumber(sent), renamed))
    await pressed
    #expect(control.state == .done)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func twoPressesInOneTurnSendOneAct() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let control = rig.rename()
    let first = Task { await control.press(renameParams) }
    let second = Task { await control.press(renameParams) }
    let sent = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(sent), renamed))
    await first.value
    await second.value
    #expect(control.state == .done)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aViewThatStopsWaitingDoesNotTurnTheAnswerIntoNone()
    async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let control = rig.rename()
    let pressing = Task { await control.press(renameParams) }
    let sent = await sentCall(farEnd)
    pressing.cancel()
    await pressing.value
    #expect(control.state == .sending)
    await farEnd.write(resultLine(callNumber(sent), renamed))
    while control.state != .done, !Task.isCancelled {
        await Task.yield()
    }
    #expect(control.result == renamed)
    // Had the answer been taken for none, the act would have gone again.
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusalEndsTheActAndTheNextPressIsANewAct() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let control = rig.rename()
    async let first: Void = control.press(renameParams)
    let sent = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(callNumber(sent), madeUpRefusal("not_ready", kind: .unavailable)))
    await first
    guard case .refused(let refused) = control.state else {
        Issue.record("not refused: \(control.state)")
        return
    }
    #expect(refused.shows == .messageAndTryAgain)
    #expect(refused.refusal?.reason == "not_ready")
    async let second: Void = control.press(renameParams)
    let again = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(again), renamed))
    await second
    #expect(requestId(sent) == .string("made-up-id-1"))
    #expect(requestId(again) == .string("made-up-id-2"))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusalForSomethingTheAppShouldNotHaveSentIsLogged()
    async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let control = rig.rename()
    async let pressed: Void = control.press(renameParams)
    let sent = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(callNumber(sent), madeUpRefusal("bad_request", kind: .invalidInput)))
    await pressed
    #expect(control.state.refusalShows == .didNotWork)
    #expect(
        rig.log.events == [
            LogEvent(
                "act_not_taken",
                [
                    LogField("call", .word("session.rename")),
                    LogField("reason", .word("bad_request")),
                ]
            )
        ])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusalTheUserCanActOnIsNotLogged() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let control = rig.rename()
    async let pressed: Void = control.press(renameParams)
    let sent = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(sent), madeUpRefusal("no_such", kind: .invalidInput)))
    await pressed
    #expect(control.state.refusalShows == .readAgainAndMessage)
    #expect(rig.log.events.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func anAnswerThatCannotBeReadMayHaveHappened() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let control = rig.rename()
    async let pressed: Void = control.press(renameParams)
    let sent = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(sent), ["at_pos": "not a place"]))
    await pressed
    #expect(control.state.refusalShows == .notKnownWhetherDone)
}

@MainActor @Test(.timeLimit(.minutes(1))) func noAnswerBeforeTheLinkDropsLeavesTheActNotConfirmed()
    async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let control = rig.rename()
    async let pressed: Void = control.press(renameParams)
    _ = await sentCall(farEnd)
    await farEnd.close()
    await pressed
    #expect(control.state == .notConfirmed)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aChallengeAtThePressLevelIsConfirmedWithTheSameRequestId() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let control = rig.rename()
    let challenge = madeUpChallenge(.press)
    async let pressed: Void = control.press(renameParams)
    let first = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(
            callNumber(first),
            madeUpRefusal("confirmation_needed", kind: .needsUser, challenge: challenge)))
    await pressed
    #expect(control.state == .confirming(challenge))
    async let confirmed: Void = control.confirm()
    let second = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(second), renamed))
    await confirmed
    #expect(control.state == .done)
    #expect(requestId(second) == requestId(first))
    guard case .object(let params) = second["params"] else {
        Issue.record("no params")
        return
    }
    #expect(params["confirm"] == .object(["challenge": .string("made-up-challenge")]))
    #expect(params["name"] == .string("Trip"))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aStrongChallengeIsNotConfirmedByAPress() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let control = rig.rename()
    let challenge = madeUpChallenge(.strong)
    async let pressed: Void = control.press(renameParams)
    let first = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(
            callNumber(first),
            madeUpRefusal("confirmation_needed", kind: .needsUser, challenge: challenge)))
    await pressed
    await control.confirm()
    #expect(control.state == .confirming(challenge))
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChallengeEndsWhenCancelledOrLeft() async {
    for leaves in [false, true] {
        let rig = ActRig()
        let farEnd = await rig.link.connect()
        let control = rig.rename()
        async let pressed: Void = control.press(renameParams)
        let first = await sentCall(farEnd)
        await farEnd.write(
            refusalLine(
                callNumber(first),
                madeUpRefusal(
                    "confirmation_needed", kind: .needsUser, challenge: madeUpChallenge(.press))))
        await pressed
        if leaves {
            control.leave()
        } else {
            control.cancel()
        }
        #expect(control.state == .ended(leaves ? .left : .cancelled))
        await control.confirm()
        #expect(await rig.link.nextIsOnlyARead(farEnd))
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChallengeRunsOutByTheAppsClock() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let control = rig.rename()
    async let pressed: Void = control.press(renameParams)
    let first = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(
            callNumber(first),
            madeUpRefusal(
                "confirmation_needed", kind: .needsUser, challenge: madeUpChallenge(.press))))
    await pressed
    await rig.runnerWaits()
    rig.clock.advance(by: 59)
    #expect(rig.clock.waitCount == 1)
    rig.clock.advance(by: 1)
    #expect(rig.clock.waitCount == 0)
    while control.state != .ended(.ranOut), !Task.isCancelled {
        await Task.yield()
    }
    #expect(control.state == .ended(.ranOut))
}

@MainActor @Test(.timeLimit(.minutes(1))) func anAnswerAfterThePageWasLeftDoesNotMoveTheAct() async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let control = rig.rename()
    async let pressed: Void = control.press(renameParams)
    let sent = await sentCall(farEnd)
    control.leave()
    await farEnd.write(resultLine(callNumber(sent), renamed))
    await pressed
    #expect(control.state == .ended(.left))
    #expect(control.result == nil)
}

@Test func theReadersFilesMakeNoActRunner() throws {
    for file in swiftFiles(of: "Core") where file.hasPrefix("Core/Service/Reader") {
        #expect(!(try source(of: file)).contains("ActRunner"), "\(file)")
    }
}

extension ActState {
    /// What the screen shows, when the act was refused.
    var refusalShows: RefusalShows? {
        if case .refused(let refused) = self { return refused.shows }
        return nil
    }
}
