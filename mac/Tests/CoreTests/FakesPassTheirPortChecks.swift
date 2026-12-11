// Each fake in TestKit passes the same checks as the Mac adapter of its port,
// so a test that runs on a fake tells the truth about the adapter.

import Foundation
import PortChecks
import Ports
import TestKit
import Testing

extension PipeFarEnd: FarEnd {}

@Test(.timeLimit(.minutes(1))) func thePipeTransportPassesTheTransportChecks() async {
    let transport = PipeTransport(listeningOn: ["/made-up/service.sock"])
    await checkLineTransport(
        LineTransportSetup(
            transport: transport, openPath: "/made-up/service.sock",
            closedPath: "/made-up/nothing.sock",
            farEnd: { await transport.nextFarEnd() }))
}

@Test(.timeLimit(.minutes(1))) func theHandClockPassesTheClockChecks() async {
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    await checkClock(clock) { seconds in
        // A wait must be waiting before the clock moves past its time.
        while clock.waitCount == 0 && seconds >= 0.05 {
            await Task.yield()
        }
        clock.advance(by: seconds)
    }
}

@Test func theCountingIdsPassTheIdChecks() {
    checkIdSource(CountingIds())
}

@Test func theLogListPassesTheLogChecks() {
    let log = LogList()
    checkEventLog(log)
    #expect(log.events.count == 2)
}

@Test func theHandClockMovesOnlyWhenMoved() {
    let start = Date(timeIntervalSince1970: 1_796_854_504)
    let clock = HandClock(startingAt: start)
    #expect(clock.now() == start)
    clock.advance(by: 90)
    #expect(clock.now() == start.addingTimeInterval(90))
    #expect(clock.elapsed() == 90)
    clock.setWallClock(to: start)
    #expect(clock.elapsed() == 90)
}

@Test func theCountingIdsCount() {
    let ids = CountingIds()
    #expect([ids.newId(), ids.newId()] == ["made-up-id-1", "made-up-id-2"])
}
