// When a job runs and when it is next, said as the canvas says it, with the
// job's own strings kept apart from the app's words.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// Wednesday 9 December 2026, 14:16 in London.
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

@Test func theTimesOfDayAreTheJobsOwnStrings() {
    let job = JobsMadeUp.job(
        "morning-notes",
        [
            "days": .array(["mon", "tue", "wed", "thu", "fri"].map(Json.string)),
            "times": .array([.string("07:30"), .string("18:00")]),
        ])
    #expect(marked(jobsSchedule(job, ownerZone: london)) == "Weekdays at [07:30] and [18:00]")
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
            == "Every day at 14:15, when something has changed")
}

@Test func aJobInAnotherZoneSaysItsZone() {
    let job = JobsMadeUp.job("flat-rota", ["zone": .string("Asia/Tokyo")])
    #expect(marked(jobsSchedule(job, ownerZone: london)) == "Every day at [14:15] ([Asia/Tokyo])")
    // The same job in the owner's zone says no zone.
    #expect(
        marked(
            jobsSchedule(job, ownerZone: DrawingZone(ownerZone: "Asia/Tokyo", orThisMacs: "UTC")))
            == "Every day at [14:15]")
}

@Test func whatIsNextIsSaidByHowFarItsDayIs() {
    #expect(jobsWhen(at("2026-12-09T15:00:00Z"), now: now, zone: london) == "15:00")
    #expect(jobsWhen(at("2026-12-10T14:15:00Z"), now: now, zone: london) == "tomorrow 14:15")
    #expect(jobsWhen(at("2026-12-14T09:00:00Z"), now: now, zone: london) == "Monday 09:00")
    #expect(
        jobsWhen(at("2026-12-16T09:00:00Z"), now: now, zone: london) == "Wednesday 16 Dec, 09:00")
    #expect(jobsWhen(at("2026-12-17T09:00:00Z"), now: now, zone: london) == "17 Dec, 09:00")
    // 23:30 in London is the next day in Tokyo.
    let tokyo = DrawingZone(ownerZone: "Asia/Tokyo", orThisMacs: "UTC")
    #expect(jobsWhen(at("2026-12-09T15:30:00Z"), now: now, zone: tokyo) == "tomorrow 00:30")
}
