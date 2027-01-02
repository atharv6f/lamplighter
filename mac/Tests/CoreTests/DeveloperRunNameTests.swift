// How a run is named on every page about one, and the day today's report is
// asked for by.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

@Test func todaysReportIsAskedForByTheUTCDay() {
    // 12:30 AM UTC on December 10 is still December 9 in New York, and the
    // report counts by the UTC day.
    let justAfterMidnight = Date(timeIntervalSince1970: 1_796_862_600)
    #expect(developerToday(justAfterMidnight) == Day(rawValue: "2026-12-10"))
    #expect(developerToday(developerNow) == Day(rawValue: "2026-12-09"))
}

@Test func aJobsRunIsNamedByItsJobAndAChatsByItsChat() {
    let job = developerRun("r1", began: "09:00", job: "bills-reminder")
    let named = developerRunName(
        job, sessions: [SessionId(rawValue: "s1"): MadeUp.session("s1")], now: developerNow,
        zone: developerZone)
    #expect(
        named == DeveloperRunName(who: .job(RecordText("bills-reminder")), when: "today 9:00 AM"))
    let chat = MadeUp.session("s1", with: ["name": .string("Invoices for 2026")])
    let chatRun = developerRun("r2", began: "14:02")
    #expect(
        developerRunName(
            chatRun, sessions: [SessionId(rawValue: "s1"): chat], now: developerNow,
            zone: developerZone
        )
        .who == .chat(.named(RecordText("Invoices for 2026"))))
    // A chat with no name yet is named by its first words, as the side menu
    // names it; one with neither, and one the store does not hold, by none.
    let firstWords = MarkedText(text: "Sort the receipts", source: .you, unseen: [], cut: false)
    let started = MadeUp.session(
        "s1",
        with: [
            "first_words": .object([
                "text": .string("Sort the receipts"), "source": .string("you"),
                "unseen": .array([]), "cut": .bool(false),
            ])
        ])
    #expect(
        developerRunName(
            chatRun, sessions: [SessionId(rawValue: "s1"): started], now: developerNow,
            zone: developerZone
        ).who == .chat(.firstWords(firstWords)))
    #expect(
        developerRunName(
            chatRun, sessions: [SessionId(rawValue: "s1"): MadeUp.session("s1")], now: developerNow,
            zone: developerZone
        ).who == .chat(.unnamed))
    #expect(
        developerRunName(chatRun, sessions: [:], now: developerNow, zone: developerZone).who
            == .chat(.unnamed))
}

@Test func aRehearsalIsNamedByTheJobOrChatItRehearses() throws {
    let chat = MadeUp.session("s1", with: ["name": .string("Invoices for 2026")])
    // A re-run of a chat's run is filed as a job named by the chat's id.
    let rerun = MadeUp.run(
        "r3", session: "s9",
        with: [
            "started_at": .string("2026-12-09T20:57:00Z"), "state": .string("ended"),
            "job": .object([
                "job": .string("s1"), "kept_here": .bool(false), "rehearsal": .bool(true),
            ]),
        ])
    #expect(
        developerRunName(
            rerun, sessions: [SessionId(rawValue: "s1"): chat], now: developerNow,
            zone: developerZone)
            == DeveloperRunName(
                who: .chat(.named(RecordText("Invoices for 2026"))), rehearsal: true,
                when: "today 8:57 PM"))
    let jobs = MadeUp.run(
        "r4", session: "s8",
        with: [
            "started_at": .string("2026-12-09T08:00:00Z"), "state": .string("ended"),
            "job": .object([
                "job": .string("bills-reminder"), "kept_here": .bool(false),
                "rehearsal": .bool(true),
            ]),
        ])
    #expect(
        developerRunName(
            jobs, sessions: [SessionId(rawValue: "s1"): chat], now: developerNow,
            zone: developerZone)
            == DeveloperRunName(
                who: .job(RecordText("bills-reminder")), rehearsal: true, when: "today 8:00 AM"))
}

@Test func aRunOfAnotherDayIsNamedWithItsDay() {
    let earlier = developerRun("r1", began: "15:00", day: "2026-12-07")
    #expect(
        developerRunName(earlier, sessions: [:], now: developerNow, zone: developerZone).when
            == "Dec 7, 3:00 PM")
}
