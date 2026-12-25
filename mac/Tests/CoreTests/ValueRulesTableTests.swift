// The times and days the app makes, against the service's own rules for
// them, read from the table the service's tests keep current
// (`tests/owner_link/value_rules.json`). A time or day of another form is
// refused by the service, and the owner sees only that the press failed.

import Core
import Foundation
import LinkRecords
import Testing

private struct ValueRules: Decodable {
    struct Rule: Decodable {
        let name: String
        let pattern: String
    }
    let rules: [Rule]
}

/// The rule of the table with this name, as a pattern the whole text must fit.
private func rule(_ name: String) throws -> NSRegularExpression {
    let file = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent()
        .appendingPathComponent("tests/owner_link/value_rules.json")
    let table = try JSONDecoder().decode(ValueRules.self, from: Data(contentsOf: file))
    let found = try #require(table.rules.first { $0.name == name })
    return try NSRegularExpression(pattern: "^(?:\(found.pattern))$")
}

private func fits(_ text: String, _ rule: NSRegularExpression) -> Bool {
    rule.firstMatch(in: text, range: NSRange(text.startIndex..., in: text)) != nil
}

/// A moment written as the service writes it, read back.
private func moment(_ text: String) throws -> Date {
    try #require(Time(text: text)).date
}

@Test func everyTimeTheAppMakesHasTheServicesForm() throws {
    let time = try rule("time")
    let moments = [
        "2026-12-09T22:15:04.000Z",
        // A whole second, midnight, the last moment of a day, a leap day.
        "2026-12-09T00:00:00.000Z", "2026-12-09T23:59:59.999Z", "2028-02-29T12:00:00.000Z",
        "1970-01-01T00:00:00.000Z", "9999-12-31T23:59:59.000Z",
    ]
    for text in moments {
        let made = Time(try moment(text)).text
        #expect(fits(made, time), "\(made) does not have the service's form")
    }
    // The table is read, and a time without milliseconds is not of the form.
    #expect(!fits("2026-12-09T22:15:04Z", time))
}

@Test func theOwnersDayHasTheServicesFormAcrossAClockChange() throws {
    let day = try rule("day")
    let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
    // London's clocks go forward at 1:00 AM UTC on March 29, 2026.
    let cases = [
        ("2026-03-28T23:30:00.000Z", "2026-03-28"),
        ("2026-03-29T00:30:00.000Z", "2026-03-29"),
        ("2026-03-29T01:30:00.000Z", "2026-03-29"),
        ("2026-10-25T00:30:00.000Z", "2026-10-25"),
        ("2026-12-31T23:59:59.000Z", "2026-12-31"),
    ]
    for (text, expected) in cases {
        let made = ownerDay(try moment(text), in: london).rawValue
        #expect(made == expected)
        #expect(fits(made, day), "\(made) does not have the service's form")
    }
    #expect(fits(developerToday(try moment("2026-01-01T00:00:00.000Z")).rawValue, day))
    #expect(!fits("20261209", day))
}
