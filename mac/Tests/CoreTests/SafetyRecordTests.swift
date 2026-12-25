// The safety record: why each decision was made, in the code's own terms;
// what came of it, in plain words; where its call was made; and the read's
// params, which stay the same all day.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private func decision(_ fields: String) throws -> DecisionRow {
    try developerRecord(
        #"{"at": "2026-12-09T14:02:00Z", "session": "s1", "flagged": false, \#(fields)}"#)
}

private func page(_ rows: [DecisionRow], rules: [String: Int]) -> RecordDecisionsReturns {
    RecordDecisionsReturns(rows: rows, byRule: rules, byEnding: [:], next: nil, atPos: 3)
}

@Test func whyNamesTheRuleAndWhatItDecided() throws {
    #expect(
        safetyRecordWhy(
            try decision(
                #""decision": "allow", "rule": "workspace_edits", "action_class": "reversible_write""#
            )) == "rule workspace_edits: allow reversible_write")
    #expect(
        safetyRecordWhy(try decision(#""decision": "ask", "rule": "web_reads""#))
            == "rule web_reads: ask")
    #expect(safetyRecordWhy(try decision(#""decision": "ask""#)) == "no rule allows it: ask")
    #expect(
        safetyRecordWhy(
            try decision(#""decision": "ask", "rule": "pushes", "strong": "cannot_undo""#))
            == "rule pushes: ask. cannot_undo")
    #expect(safetyRecordWhy(try decision(#""mode_to": "read_only""#)) == "mode change")
}

@Test func whatCameOfEachDecisionIsSaidInPlainWords() throws {
    #expect(safetyRecordOutcome(try decision(#""decision": "allow""#)).said == "Allowed")
    #expect(safetyRecordOutcome(try decision(#""decision": "deny""#)).said == "Refused")
    #expect(safetyRecordOutcome(try decision(#""decision": "skipped""#)).said == "Not reached")
    #expect(safetyRecordOutcome(try decision(#""mode_to": "auto""#)).said == "Recorded")
    #expect(
        safetyRecordOutcome(try decision(#""decision": "made_up_later""#)).said
            == "Not known to this app")
}

@Test func aQuestionSaysHowItEndedOrThatItWaits() throws {
    let waiting = try decision(#""decision": "ask""#)
    #expect(
        safetyRecordOutcome(waiting) == SafetyRecordOutcome(said: "Asked. Waiting", ending: nil))
    let answered = try decision(#""decision": "ask", "strong": "adds_power", "ending": "yes""#)
    #expect(
        safetyRecordOutcome(answered)
            == SafetyRecordOutcome(
                said: "Asked, stronger confirmation.",
                ending: QuestionWords.ending.shown(QuestionEnding.yes)))
}

@Test func theMarkShowsWhatWaitsAndWhatWasRefused() throws {
    let row = { (fields: String) in
        safetyRecordRow(
            try decision(fields), session: nil, now: developerNow, zone: developerZone)
    }
    #expect(try row(#""decision": "deny""#).mark == .refused)
    #expect(try row(#""decision": "ask""#).mark == .waiting)
    #expect(try row(#""decision": "ask", "ending": "no""#).mark == .quiet)
    #expect(try row(#""decision": "allow""#).mark == .quiet)
}

@Test func aCallSaysWhereItWasMadeAndOpensItsStep() throws {
    let job = MadeUp.session(
        "s1",
        with: [
            "session_kind": .string("job"),
            "job": .object([
                "job": .string("flat-rota"), "private": .bool(false), "rehearsal": .bool(false),
            ]),
        ])
    let call = try decision(
        #""decision": "ask", "tool": "slack_post", "run": "r1", "step": "i4""#)
    let row = safetyRecordRow(call, session: job, now: developerNow, zone: developerZone)
    #expect(
        row.what
            == .call(
                tool: RecordText("slack_post", look: .mono), place: .job(RecordText("flat-rota"))))
    #expect(
        row.opens
            == .runStep(
                SessionId(rawValue: "s1"), RunId(rawValue: "r1"), ItemId(rawValue: "i4")))
    #expect(row.at == "2:02 PM")
    let privateChat = MadeUp.session(
        "s1", with: ["name": .string("Tax papers"), "private": .bool(true)])
    let other = safetyRecordRow(
        try decision(#""decision": "allow", "tool": "read_file""#), session: privateChat,
        now: developerNow, zone: developerZone)
    #expect(
        other.what
            == .call(
                tool: RecordText("read_file", look: .mono),
                place: .chat(.named(RecordText("Tax papers")), isPrivate: true)))
    // A decision outside a step opens nothing.
    #expect(other.opens == nil)
}

@Test func aModeChangeNamesItsChatAndTheNewMode() throws {
    let chat = MadeUp.session("s1", with: ["name": .string("Evening notes")])
    let row = safetyRecordRow(
        try decision(#""mode_to": "read_only""#), session: chat, now: developerNow,
        zone: developerZone)
    #expect(
        row.what
            == .modeChange(
                chat: .named(RecordText("Evening notes")),
                to: SharedWords.permissionMode.shown(PermissionMode.readOnly)))
}

@Test func aChatWithNoNameIsNamedByItsFirstWordsAsTheSideMenuNamesIt() throws {
    let words = MarkedText(text: "Plan the made-up trip", source: .you, unseen: [], cut: false)
    let chat = MadeUp.session(
        "s1",
        with: [
            "first_words": .object([
                "text": .string(words.text), "source": .string("you"), "unseen": .array([]),
                "cut": .bool(false),
            ])
        ])
    let call = safetyRecordRow(
        try decision(#""decision": "allow", "tool": "read_file""#), session: chat,
        now: developerNow, zone: developerZone)
    #expect(
        call.what
            == .call(
                tool: RecordText("read_file", look: .mono),
                place: .chat(.firstWords(words), isPrivate: false)))
    let mode = safetyRecordRow(
        try decision(#""mode_to": "read_only""#), session: chat, now: developerNow,
        zone: developerZone)
    #expect(
        mode.what
            == .modeChange(
                chat: .firstWords(words),
                to: SharedWords.permissionMode.shown(PermissionMode.readOnly)))
}

@Test func anEarlierDaysDecisionShowsItsDay() throws {
    let row = safetyRecordRow(
        try developerRecord(
            #"{"at": "2026-12-08T21:00:00Z", "session": "s1", "flagged": true, "decision": "allow"}"#
        ),
        session: nil, now: developerNow, zone: developerZone)
    #expect(row.at == "Dec 8, 9:00 PM")
    #expect(row.flagged)
}

@MainActor @Test func theRecordKeepsTheRowsInOrderAndListsEachRuleOnce() throws {
    let first = page(
        [try decision(#""decision": "ask", "rule": "web_reads""#)],
        rules: ["web_reads": 1, "pushes": 2])
    let second = page(
        [try decision(#""decision": "deny", "rule": "pushes""#)], rules: ["pushes": 2])
    let state = safetyRecordState(
        PagedList(pages: [first, second], more: .end), store: Store(), now: developerNow,
        zone: developerZone)
    #expect(state.rows.map(\.mark) == [.waiting, .refused])
    #expect(
        state.rules.map(\.shown)
            == [RecordText("pushes", look: .mono), RecordText("web_reads", look: .mono)])
}

@Test func eachPeriodStartsAtAMidnightOfTheOwnersDay() {
    let morning = Date(timeIntervalSince1970: 1_796_774_400 + 9 * 3_600)
    let today = safetyRecordParams(.today, rule: nil, now: developerNow, zone: developerZone)
    #expect(today.from == Time(Date(timeIntervalSince1970: 1_796_774_400)))
    #expect(today == safetyRecordParams(.today, rule: nil, now: morning, zone: developerZone))
    let week = safetyRecordParams(
        .lastSevenDays, rule: SafetyRecordRule(name: "pushes"), now: developerNow,
        zone: developerZone)
    #expect(week.from == Time(Date(timeIntervalSince1970: 1_796_256_000)))
    #expect(week.rule == "pushes")
}

@MainActor @Test func theSafetyRecordIsFedByEveryItemChange() throws {
    let row = try #require(readFeedRows.first { $0.read == "record.decisions" })
    let store = Store()
    let item = MadeUp.messageItem("i1", second: 4)
    #expect(row.feeds(.item(item, in: SessionId(rawValue: "s1")), .object([:]), store))
    #expect(!row.feeds(.statusSignal, .object([:]), store))
    #expect(!row.feeds(.marksMoved(["settings"]), .object([:]), store))
}
