// The presses under a page's control after its act: "Try again" after a
// refusal is drawn only where the page has no button of its own that does it.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Screens

@MainActor private func after(pressAgain: (@MainActor () -> Void)?)
    -> PageActAfter<JobRemoveParams, JobRemoveReturns>
{
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let source = Source(
        role: .service, transport: PipeTransport(listeningOn: []), clock: clock, log: LogList(),
        appVersion: "made-up")
    let runner = ActRunner(
        client: source.client, ids: CountingIds(), clock: clock, log: LogList(),
        presence: ScriptedPresence(), signer: KeysInMemory(), maySend: { _ in true })
    return PageActAfter(
        control: runner.control(for: Calls.jobRemove),
        zone: DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC"), pressAgain: pressAgain)
}

@MainActor @Test func aPageWithItsOwnButtonDrawsNoSecondOneAfterARefusal() {
    #expect(after(pressAgain: nil).offers == [.tryAgain, .seeWhatWasSaved])
}

@MainActor @Test func aPageWithoutOneDrawsThePressAfterARefusal() {
    #expect(after(pressAgain: {}).offers == [.pressAgain, .tryAgain, .seeWhatWasSaved])
}
