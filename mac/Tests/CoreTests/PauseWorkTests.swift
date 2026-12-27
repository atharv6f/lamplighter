// "Pause everything": the switch says since when, isn't drawn for a service
// that can't pause, and sends one act for each way it is flipped. The data is
// made up.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// Wednesday, December 9, 2026, 2:15:04 PM in London.
private let now = Date(timeIntervalSince1970: 1_796_825_704)

private func shown(
    _ state: WatcherState = .serving, pausedSince: String? = nil,
    offered: [String] = ["link", "watch", "pause_work"]
) -> PauseShown {
    let since = pausedSince.map { Json.string($0) } ?? .null
    let status = MadeUp.status(with: ["state": .string("serving"), "paused_since": since])
    return pauseShown(
        state, status: status,
        facts: LinkFacts(hello: MadeUp.hello(offered)), now: now, zone: london)
}

@Test func theSwitchSaysWhatItWouldStopAndThenSinceWhen() {
    #expect(shown() == PauseShown(on: false, line: PauseWords.offLine, press: .yes))
    #expect(
        shown(pausedSince: "2026-12-09T14:00:00Z")
            == PauseShown(on: true, line: "Paused since 2:00 PM", press: .yes))
    #expect(shown(pausedSince: "2026-12-08T22:00:00Z").line == "Paused since Dec 8, 10:00 PM")
}

@Test func theSwitchIsLeftOutOfAServiceThatCannotPause() {
    #expect(shown(offered: ["link", "watch"]).press == .leftOut)
    #expect(shown(.reconnecting).press == .disabled(.reconnecting))
}

@MainActor @Test(.timeLimit(.minutes(1))) func eachWaySendsItsOwnActInOnePress() async {
    let rig = ActRig(capabilities: ["link", "pause_work"])
    let farEnd = await rig.link.connect()
    let pauseSwitch = PauseSwitch(acts: rig.runner)
    #expect(pauseSwitch.takesPress)

    async let paused: Void = pauseSwitch.flipped(to: true)
    let pause = await sentCall(farEnd)
    #expect(pause["method"] == .string("work.pause"))
    #expect(!pauseSwitch.takesPress)
    await farEnd.write(resultLine(callNumber(pause), WorkPauseReturns(atPos: 8)))
    await paused
    #expect(pauseSwitch.pause?.state == .done)

    async let resumed: Void = pauseSwitch.flipped(to: false)
    let resume = await sentCall(farEnd)
    #expect(resume["method"] == .string("work.resume"))
    await farEnd.write(resultLine(callNumber(resume), WorkResumeReturns(atPos: 9)))
    await resumed
    #expect(pauseSwitch.resume?.state == .done)
    #expect(pauseSwitch.takesPress)
}

@MainActor @Test func aSourceThatTakesNoActHasNoPressToTake() {
    #expect(!PauseSwitch(acts: nil).takesPress)
}
