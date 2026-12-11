// The Mac's clock, ids and log against their ports' checks, and the shape of
// a line in the log.

import Foundation
import PortChecks
import Ports
import Testing

@testable import MacAdapters

@Test(.timeLimit(.minutes(1))) func theSystemClockPassesTheClockChecks() async {
    await checkClock(SystemClock()) { seconds in
        try? await Task.sleep(for: .seconds(seconds))
    }
}

@Test func theSystemIdsPassTheIdChecks() {
    checkIdSource(SystemIds())
}

@Test func anIdIsALowercaseUUID() {
    let id = SystemIds().newId()
    #expect(UUID(uuidString: id) != nil)
    #expect(id == id.lowercased())
}

@Test func theSystemLogPassesTheLogChecks() {
    checkEventLog(SystemLog(subsystem: "io.github.atharv6f.lamplighter.tests"))
}

@Test func aLineIsTheNameThenEachFieldInOrder() {
    let event = LogEvent(
        "link_closed",
        [
            LogField("reason", .word("dropped")), LogField("calls", .count(3)),
            LogField("open_for", .seconds(12.5)),
        ])
    #expect(SystemLog.line(of: event) == "link_closed reason=dropped calls=3 open_for=12.500s")
    #expect(SystemLog.line(of: LogEvent("app_started")) == "app_started")
}
