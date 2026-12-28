// When a job runs and when it is next, said as the canvas says it, with the
// job's own strings kept apart from the app's words.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// Wednesday, December 9, 2026, 2:16 PM in London.
private let now = Time(text: "2026-12-09T14:16:00Z")!.date

private func at(_ text: String) -> Date {
    Time(text: text)!.date
}

private func words(_ line: JobsLine) -> String {
    line.pieces.map { piece in
        switch piece {
        case .words(let words): words.text
        case .record(let text): text.drawnPieces.map(plain).joined()
        }
    }.joined()
}

/// The schedule as a plain string, with each record's string in brackets so
/// a test sees which pieces are the record's.
private func marked(_ line: JobsLine) -> String {
    line.pieces.map { piece in
        switch piece {
        case .words(let words): words.text
        case .record(let text): "[" + text.drawnPieces.map(plain).joined() + "]"
        }
    }.joined()
}

private func plain(_ piece: TextPiece) -> String {
    if case .shown(let characters) = piece { return characters }
    return "?"
}

@Test func theDaysOfAScheduleAreSaidAsTheCanvasSaysThem() {
    #expect(jobsDays(nil) == "Every day")
    #expect(jobsDays([.mon, .tue, .wed, .thu, .fri, .sat, .sun]) == "Every day")
    #expect(jobsDays([.fri, .mon, .tue, .wed, .thu]) == "Weekdays")
    #expect(jobsDays([.sun, .sat]) == "Weekends")
    #expect(jobsDays([.wed]) == "Wednesdays")
    #expect(jobsDays([.wed, .mon]) == "Mondays and Wednesdays")
    #expect(jobsDays([.fri, .mon, .wed]) == "Mondays, Wednesdays and Fridays")
}

@Test func anIntervalIsSaidInHoursWhenItIsWholeHours() {
    #expect(jobsInterval(120) == "Every 2 hours")
    #expect(jobsInterval(60) == "Every hour")
    #expect(jobsInterval(90) == "Every 90 minutes")
    #expect(jobsInterval(1) == "Every minute")
}

@Test func aJobsTimesAreShownAsEveryOtherTime() {
    let job = JobsMadeUp.job(
        "morning-notes",
        [
            "days": .array(["mon", "tue", "wed", "thu", "fri"].map(Json.string)),
            "times": .array([.string("07:30"), .string("18:00")]),
        ])
    #expect(marked(jobsSchedule(job, ownerZone: london)) == "Weekdays at 7:30 AM and 6:00 PM")
}

@Test func aJobThatLooksFirstSaysWhatItWaitsFor() {
    let pages = JobsMadeUp.job(
        "release-watch",
        [
            "times": .null, "every_minutes": .int(120),
            "first_look": .object(["addresses": .array([.string("https://larkspur.example.org")])]),
        ])
    #expect(
        words(jobsSchedule(pages, ownerZone: london)) == "Every 2 hours, when a page has changed")
    let script = JobsMadeUp.job(
        "inbox-digest", ["first_look": .object(["addresses": .array([])])])
    #expect(
        words(jobsSchedule(script, ownerZone: london))
            == "Every day at 2:15 PM, when something has changed")
}

/// A job with these starts, as the service gives one: none of the older fields.
private func started(_ starts: [Json], tools: [String] = ["gmail__get_message"]) -> Job {
    JobsMadeUp.job(
        "post-room",
        [
            "times": .null, "starts": .array(starts), "next_due": .null,
            "connector_tools": .array(tools.map(Json.string)),
        ])
}

private func email(in account: String = "gmail", from senders: [String] = []) -> Json {
    .object([
        "kind": .string("email"), "account": .string(account),
        "senders": .array(senders.map(Json.string)),
    ])
}

@Test func aJobThatNewEmailStartsSaysWhose() {
    #expect(marked(jobsSchedule(started([email()]), ownerZone: london)) == "When new email arrives")
    let some = started([email(from: ["jo@larkspur.example", "rowan.example"])])
    #expect(
        marked(jobsSchedule(some, ownerZone: london))
            == "When new email arrives from [jo@larkspur.example] and [rowan.example]")
    #expect(jobsOften(some) == "On new email")
    // With two accounts of Gmail it says which one.
    let two = started(
        [email(in: "gmail2")], tools: ["gmail__get_message", "gmail2__get_message"])
    #expect(
        marked(jobsSchedule(two, ownerZone: london))
            == "When new email arrives in [Gmail (gmail2)]")
    let accounts = [
        madeUpConnector("gmail"), madeUpConnector("gmail2", of: "gmail", name: "Work"),
    ]
    #expect(
        marked(jobsSchedule(two, accounts: accounts, ownerZone: london))
            == "When new email arrives in [Gmail (Work)]")
}

@Test func aJobWithSeveralStartsSaysEach() {
    let friday: Json = .object([
        "kind": .string("times"), "times": .array([.string("18:00")]),
        "days": .array([.string("fri")]),
    ])
    let half: Json = .object(["kind": .string("every"), "minutes": .int(30)])
    let job = started([friday, half, email()])
    #expect(
        marked(jobsSchedule(job, ownerZone: london))
            == "Fridays at 6:00 PM. Every 30 minutes. When new email arrives")
    #expect(jobsOften(job) == "Several ways")
}

@Test func aJobInAnotherZoneSaysItsZone() {
    let job = JobsMadeUp.job("flat-rota", ["zone": .string("Asia/Tokyo")])
    #expect(marked(jobsSchedule(job, ownerZone: london)) == "Every day at 2:15 PM ([Asia/Tokyo])")
    // The same job in the owner's zone says no zone.
    #expect(
        marked(
            jobsSchedule(job, ownerZone: DrawingZone(ownerZone: "Asia/Tokyo", orThisMacs: "UTC")))
            == "Every day at 2:15 PM")
}

@Test func whatIsNextIsSaidByHowFarItsDayIs() {
    #expect(jobsWhen(at("2026-12-09T15:00:00Z"), now: now, zone: london) == "3:00 PM")
    #expect(jobsWhen(at("2026-12-10T14:15:00Z"), now: now, zone: london) == "tomorrow 2:15 PM")
    #expect(jobsWhen(at("2026-12-14T09:00:00Z"), now: now, zone: london) == "Monday 9:00 AM")
    #expect(
        jobsWhen(at("2026-12-16T09:00:00Z"), now: now, zone: london) == "Wednesday, Dec 16, 9:00 AM"
    )
    #expect(jobsWhen(at("2026-12-17T09:00:00Z"), now: now, zone: london) == "Dec 17, 9:00 AM")
    // 11:30 PM in London is the next day in Tokyo.
    let tokyo = DrawingZone(ownerZone: "Asia/Tokyo", orThisMacs: "UTC")
    #expect(jobsWhen(at("2026-12-09T15:30:00Z"), now: now, zone: tokyo) == "tomorrow 12:30 AM")
}
