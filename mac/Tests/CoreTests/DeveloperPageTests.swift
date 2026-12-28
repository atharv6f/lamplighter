// The Developer page: the trial copy's row by the trial copy's state, "Open
// Phoenix" on the trace port only, the rows about one run on today's newest
// run, and how a run is named on every developer page.

import Foundation
import LinkRecords
import Ports
import TestKit
import Testing
import Words

@testable import Core

private let noDay = ReadState<RecordDayReturns>.notAsked
private let noSettings = ReadState<SettingsGetReturns>.notAsked

private func trialRow(_ trial: TrialState?) -> DeveloperTrialRow {
    developerPageState(day: noDay, settings: noSettings, trial: trial).trial
}

@Test func theTrialRowStartsTheCopyOnlyWhileItIsNotBeingOpened() {
    #expect(trialRow(.off) == .opens)
    #expect(trialRow(.off).startsOnPress)
    #expect(trialRow(.opening) == .opening)
    #expect(!trialRow(.opening).startsOnPress)
    #expect(trialRow(.linked) == .opening)
    #expect(!trialRow(.linked).startsOnPress)
    // A press after a failure tries again.
    #expect(trialRow(.couldNotOpen(.notLinked)).startsOnPress)
    // A trial copy, or a picture, cannot open one.
    #expect(trialRow(nil) == .notFromHere)
    #expect(!trialRow(nil).startsOnPress)
}

@Test func eachWayTheTrialCopyCouldNotOpenIsSaid() {
    let failed = StepFailure(
        reason: "made-up", message: "made-up message", ending: .exited(code: 1))
    let silent = StepFailure(reason: "made-up", message: nil, ending: .exited(code: 1))
    let unread = StepFailure(reason: StepReason.badOutput, message: nil, ending: .exited(code: 0))
    let cases: [(TrialProblem, DeveloperTrialProblem)] = [
        (.step(.failed(failed)), .didNotStart(.message(RecordText("made-up message")))),
        // A failure with no message of its own still says why, in the app's
        // words for how the command ended.
        (.step(.failed(silent)), .didNotStart(.words("It ended with exit code 1."))),
        (.step(.failed(unread)), .didNotStart(.words("It gave an answer this app cannot read."))),
        (.step(.notRun(.couldNotStart)), .didNotStart(.words("The command could not be started."))),
        (.step(.done([:])), .didNotLink),
        (.noSocket, .didNotLink),
        (.socketFolder(.writable), .unsafeFolder),
        (.notLinked, .didNotLink),
    ]
    for (problem, said) in cases {
        #expect(trialRow(.couldNotOpen(problem)) == .couldNotOpen(said))
    }
}

@Test func phoenixOpensOnlyOnTheTracePortOfThisMac() throws {
    let settings: SettingsGetReturns = try developerRecord(
        #"{"settings": {"day_follows_zone": true, "default_mode": "auto", "default_thinking": "normal", "default_answers": "normal","#
            + #" "notices_to_phone": false, "trace_port": 6006, "trace_viewer_up": true},"#
            + #" "rev": "r1", "at_pos": 3}"#)
    let shown = developerPageState(day: noDay, settings: .loaded(settings), trial: nil)
    #expect(
        shown.phoenix?.checked == checkedTraceAddress("http://127.0.0.1:6006/", tracePort: 6006))
    #expect(shown.phoenix?.checked != nil)
    let noPort: SettingsGetReturns = try developerRecord(
        #"{"settings": {"day_follows_zone": true, "default_mode": "auto", "default_thinking": "normal", "default_answers": "normal","#
            + #" "notices_to_phone": false, "trace_viewer_up": false}, "rev": "r1", "at_pos": 3}"#)
    #expect(developerPageState(day: noDay, settings: .loaded(noPort), trial: nil).phoenix == nil)
    #expect(developerPageState(day: noDay, settings: .loading, trial: nil).phoenix == nil)
}

@Test func theRowsAboutOneRunOpenOnTodaysNewestRun() {
    let day = RecordDayReturns(
        models: [],
        runs: [
            developerRun("r1", began: "09:00"), developerRun("r2", began: "14:00"),
            developerRun("r3", began: "11:00"),
        ], checks: [:], noReplyCalls: 0, lines: [], atPos: 3)
    let shown = developerPageState(day: .loaded(day), settings: noSettings, trial: nil)
    #expect(shown.newestRun == .run(RunId(rawValue: "r2")))
    let empty = RecordDayReturns(
        models: [], runs: [], checks: [:], noReplyCalls: 0, lines: [], atPos: 3)
    #expect(
        developerPageState(day: .loaded(empty), settings: noSettings, trial: nil).newestRun
            == .none)
}

@Test func theRowsAboutOneRunSayNothingFalseWhileTodaysRunsAreRead() {
    // While the report is on its way the rows wait: no "No run today yet".
    #expect(
        developerPageState(day: .loading, settings: noSettings, trial: nil).newestRun == .looking)
    #expect(
        developerPageState(day: .notAsked, settings: noSettings, trial: nil).newestRun == .looking)
    #expect(
        developerPageState(day: .failed(.noAnswer), settings: noSettings, trial: nil).newestRun
            == .notRead)
}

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
                "job": .string("s1"), "private": .bool(false), "rehearsal": .bool(true),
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
                "job": .string("bills-reminder"), "private": .bool(false), "rehearsal": .bool(true),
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
