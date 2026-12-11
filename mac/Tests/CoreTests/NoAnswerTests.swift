// An act with no answer: one repeat by itself, with the same request id and
// params, only when each of its conditions holds; "Try again" with the same
// id; "See what was saved"; a late answer; and the 12 hours.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

extension ActRig {
    /// Presses, and drops the link once the act is sent. Acts may not be
    /// sent until the test says so again. Gives the line that was sent.
    func pressAndDrop(
        _ control: ActControl<SessionRenameParams, SessionRenameReturns>,
        stillAsShown: @escaping @MainActor () -> Bool = { true }
    ) async -> [String: Json] {
        let farEnd = await link.connect()
        async let pressed: Void = control.press(renameParams, stillAsShown: stillAsShown)
        let sent = await sentCall(farEnd)
        sendSwitch.mayBeSent = false
        await farEnd.close()
        await pressed
        return sent
    }

    /// Connects again and lets acts be sent.
    func linkBack() async -> PipeFarEnd {
        let farEnd = await link.connect()
        sendSwitch.mayBeSent = true
        return farEnd
    }

    func until(_ condition: () -> Bool) async {
        // A time limit cancels the test, and a loop that never asks would
        // hold it for ever.
        while !condition(), !Task.isCancelled {
            await Task.yield()
        }
    }
}

/// Whether the record a press was made on still has the mark it had.
@MainActor private final class DrawnRecord {
    var stillAsShown = true
}

@MainActor @Test(.timeLimit(.minutes(1)))
func anActWithNoAnswerGoesOnceMoreByItselfWhenTheLinkIsBack() async {
    let rig = ActRig()
    let control = rig.rename()
    let first = await rig.pressAndDrop(control)
    #expect(control.state == .notConfirmed)
    let farEnd = await rig.linkBack()
    let repeated = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(repeated), renamed))
    await rig.until { control.state == .done }
    #expect(control.result == renamed)
    #expect(repeated["method"] == first["method"])
    #expect(repeated["params"] == first["params"])
    #expect(requestId(repeated) == .string("made-up-id-1"))
}

@MainActor @Test(.timeLimit(.minutes(1))) func theRepeatWaitsUntilTheActMayBeSent() async {
    let rig = ActRig()
    let control = rig.rename()
    _ = await rig.pressAndDrop(control)
    let farEnd = await rig.link.connect()
    #expect(await rig.link.nextIsOnlyARead(farEnd))
    rig.sendSwitch.mayBeSent = true
    let repeated = await sentCall(farEnd)
    #expect(requestId(repeated) == .string("made-up-id-1"))
}

@MainActor @Test(.timeLimit(.minutes(1))) func noRepeatMoreThanTenSecondsAfterThePress() async {
    let rig = ActRig()
    let control = rig.rename()
    _ = await rig.pressAndDrop(control)
    await rig.runnerWaits()
    rig.clock.advance(by: 10)
    let farEnd = await rig.linkBack()
    #expect(await rig.link.nextIsOnlyARead(farEnd))
    #expect(control.state == .notConfirmed)
}

@MainActor @Test(.timeLimit(.minutes(1))) func noRepeatAfterTheMacSlept() async {
    let rig = ActRig()
    let control = rig.rename()
    _ = await rig.pressAndDrop(control)
    rig.runner.macWillSleep()
    let farEnd = await rig.linkBack()
    #expect(await rig.link.nextIsOnlyARead(farEnd))
    #expect(control.state == .notConfirmed)
}

@MainActor @Test(.timeLimit(.minutes(1))) func noRepeatWhenTheRecordNoLongerShowsWhatWasShown()
    async
{
    let rig = ActRig()
    let control = rig.rename()
    let record = DrawnRecord()
    _ = await rig.pressAndDrop(control) { record.stillAsShown }
    record.stillAsShown = false
    let farEnd = await rig.linkBack()
    #expect(await rig.link.nextIsOnlyARead(farEnd))
    #expect(control.state == .notConfirmed)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theRepeatGoesOnlyOnce() async {
    let rig = ActRig()
    let control = rig.rename()
    _ = await rig.pressAndDrop(control)
    let second = await rig.linkBack()
    _ = await sentCall(second)
    rig.sendSwitch.mayBeSent = false
    await second.close()
    await rig.until { control.state == .notConfirmed }
    let third = await rig.linkBack()
    #expect(await rig.link.nextIsOnlyARead(third))
    #expect(control.state == .notConfirmed)
}

@MainActor @Test(.timeLimit(.minutes(1))) func tryAgainSendsTheSameActWithTheSameRequestId() async {
    let rig = ActRig()
    let control = rig.rename()
    rig.runner.macWillSleep()
    let first = await rig.pressAndDrop(control)
    rig.runner.macWillSleep()
    let farEnd = await rig.linkBack()
    async let tried: Void = control.tryAgain()
    let again = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(again), renamed))
    await tried
    #expect(control.state == .done)
    #expect(again["params"] == first["params"])
}

@MainActor @Test(.timeLimit(.minutes(1))) func tryAgainIsNotSentWhileTheActMayNotBeSent() async {
    let rig = ActRig()
    let control = rig.rename()
    _ = await rig.pressAndDrop(control)
    rig.runner.macWillSleep()
    let farEnd = await rig.link.connect()
    await control.tryAgain()
    #expect(control.state == .notConfirmed)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func seeWhatWasSavedForgetsTheAct() async {
    let rig = ActRig()
    let control = rig.rename()
    _ = await rig.pressAndDrop(control)
    rig.runner.macWillSleep()
    control.seeWhatWasSaved()
    #expect(control.state == .ended(.forgotten))
    let farEnd = await rig.linkBack()
    await control.tryAgain()
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aLateFirstAnswerEndsTheActDone() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let control = rig.rename()
    async let pressed: Void = control.press(renameParams)
    let sent = await sentCall(farEnd)
    // The two clocks are one in the app.
    rig.clock.advance(by: Limits.callAnswerSeconds)
    rig.link.linkClock.advance(by: Limits.callAnswerSeconds)
    await pressed
    #expect(control.state == .notConfirmed)
    await farEnd.write(resultLine(callNumber(sent), renamed))
    await rig.until { control.state == .done }
    #expect(control.result == renamed)
}

@MainActor @Test(.timeLimit(.minutes(1))) func anActWithNoAnswerIsForgottenAfterTwelveHours() async
{
    let rig = ActRig()
    let control = rig.rename()
    _ = await rig.pressAndDrop(control)
    // The time for the repeat passes first.
    await rig.runnerWaits()
    rig.clock.advance(by: Limits.actRepeatSeconds)
    await rig.until { rig.clock.waitCount == 1 }
    rig.clock.advance(by: Limits.tryAgainSeconds - Limits.actRepeatSeconds - 1)
    #expect(rig.clock.waitCount == 1)
    rig.clock.advance(by: 1)
    await rig.until { control.state == .ended(.forgotten) }
    #expect(control.state == .ended(.forgotten))
}
