// The weekly audit: which sampled run the card shows and what the page says
// around it, what a sampled run's card says, and "So far" from the rates of
// `audit.sample`.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// 14:16:04 on Wednesday 9 December 2026, in London.
private let now = Date(timeIntervalSince1970: 1_796_825_764)

private func sampled(_ id: String, label: String? = nil, fields: String = "") -> String {
    let run = ActivityMadeUp.run(
        id, session: "ses_\(id)", outcome: "pass",
        fields: fields + (label.map { #""label": "\#($0)","# } ?? ""))
    let labelled = label.map { #", "label": "\#($0)""# } ?? ""
    return #"""
        {"run": \#(run), "first_message": {"source": "you", "text": "made-up ask", "cut": false,
         "unseen": []}, "reply": {"source": "model", "text": "made-up reply", "cut": false,
         "unseen": []}\#(labelled)}
        """#
}

private func sample(_ runs: [String], rates: [String] = []) -> AuditSampleReturns {
    ActivityMadeUp.decoded(
        #"""
        {"week_of": "2026-12-07", "runs": [\#(runs.joined(separator: ","))],
         "rates": [\#(rates.joined(separator: ","))], "second_look": [], "at_pos": 1}
        """#)
}

private func rate(_ check: String, wrong: Int, of labelled: Int, low: Int, high: Int) -> String {
    #"""
    {"check": "\#(check)", "labelled": \#(labelled), "wrong": \#(wrong), "low_ppm": \#(low),
     "high_ppm": \#(high)}
    """#
}

private func verdict(check: String, strength: String, evidence: [String] = []) -> String {
    let lines = evidence.map {
        #"{"evidence_kind": "file", "text": {"source": "harness", "text": "\#($0)", "cut": false, "unseen": []}, "ref": null}"#
    }
    return #"""
        "verdict": {"outcome": "pass", "strength": "\#(strength)", "measured": "clean",
         "check": "\#(check)", "check_hash": "made-up", "read_outside": false,
         "evidence": [\#(lines.joined(separator: ","))]},
        """#
}

@MainActor private func state(
    _ answer: AuditSampleReturns, skipped: Set<String> = [], labelled: Set<String> = []
) -> AuditState {
    auditState(
        answer, skipped: Set(skipped.map { RunId(rawValue: $0) }),
        labelled: Set(labelled.map { RunId(rawValue: $0) }), store: Store(), now: now,
        zone: london)
}

private func shownRun(_ state: AuditState) -> String? {
    guard case .run(let facts) = state.shown else { return nil }
    return facts.run.rawValue
}

@MainActor @Test func theCardShowsTheFirstRunWithNoLabelThatWasNotSkipped() {
    let answer = sample([
        sampled("run_one", label: "right"), sampled("run_two"), sampled("run_three"),
    ])
    let lead = ActivityWords.auditLead
    #expect(shownRun(state(answer)) == "run_two")
    #expect(state(answer).lead == lead + " " + "This is run 2 of 3.")
    #expect(shownRun(state(answer, skipped: ["run_two"])) == "run_three")
    #expect(state(answer, skipped: ["run_two"]).lead == lead + " " + "This is run 3 of 3.")
    // A run labelled outside this page is never offered, skipped or not.
    #expect(state(answer, skipped: ["run_two", "run_three"]).shown == .skippedLeft(2))
    #expect(state(answer, skipped: ["run_two", "run_three"]).lead == lead)
    let labelled = sample([sampled("run_one", label: "right"), sampled("run_two", label: "wrong")])
    #expect(state(labelled).shown == .allLabelled)
    #expect(state(sample([])).shown == .empty)
}

@MainActor @Test func aRunLabelledOnThisVisitGivesWayToTheNextBeforeTheReadComesBack() {
    let answer = sample([sampled("run_one"), sampled("run_two")])
    #expect(shownRun(state(answer, labelled: ["run_one"])) == "run_two")
    #expect(
        state(answer, labelled: ["run_one"]).lead
            == ActivityWords.auditLead + " " + "This is run 2 of 2.")
    // A labelled run is not left over, so skipping the rest leaves one.
    #expect(state(answer, skipped: ["run_two"], labelled: ["run_one"]).shown == .skippedLeft(1))
    #expect(state(answer, labelled: ["run_one", "run_two"]).shown == .allLabelled)
}

@MainActor @Test func aSampledRunSaysWhatItChangedAndWhyItPassed() {
    func facts(_ fields: String) -> AuditRunFacts? {
        guard case .run(let facts) = state(sample([sampled("run_one", fields: fields)])).shown
        else { return nil }
        return facts
    }
    let job = #""job": \#(ActivityMadeUp.jobName("morning-notes")), "#
    let ownCheck = facts(
        job + verdict(check: "notes-open", strength: "verifies", evidence: ["one", "two"])
            + #""started_at": "2026-12-08T07:30:00Z", "changes": 3,"#)
    #expect(ownCheck?.title == .record(RecordText("morning-notes")))
    #expect(ownCheck?.when == "Tuesday 07:30")
    #expect(ownCheck?.firstMessage?.text == "made-up ask")
    #expect(ownCheck?.reply.text == "made-up reply")
    #expect(ownCheck?.changed == "3 changes")
    #expect(ownCheck?.verdict == .said([.words("Passed. The job's own check, which verifies.")]))
    #expect(ownCheck?.evidence.map(\.text) == ["one", "two"])

    let weak = facts(job + verdict(check: "notes-open", strength: "necessary_only"))
    #expect(
        weak?.verdict
            == .said([
                .words(
                    "Passed. The job's own check, which shows only that nothing obviously went wrong."
                )
            ]))
    #expect(weak?.changed == "Nothing")
    #expect(weak?.evidence == [])

    let builtIn = facts(verdict(check: "claims", strength: "necessary_only") + #""changes": 1,"#)
    #expect(builtIn?.verdict == .said([.words(ActivityWords.passedBuiltIn)]))
    #expect(builtIn?.changed == "1 change")

    let chats = facts(verdict(check: "tests-pass", strength: "verifies"))
    #expect(
        chats?.verdict
            == .said([
                .words("Passed. The check "), .value(RecordText("tests-pass", look: .mono)),
                .words(", which verifies."),
            ]))
}

@Test func aSampledRunSaysTheDayItRanAndItsDateOnceAWeekHasPassed() {
    let minute: TimeInterval = 60
    let today = now.addingTimeInterval(-400 * minute)
    let earlier = now.addingTimeInterval(-10 * 24 * 60 * minute)
    #expect(auditWhen(today, now: now, in: london) == "Today 07:36")
    #expect(auditWhen(earlier, now: now, in: london) == "29 Nov 14:16")
}

@Test func soFarAddsTheChecksUpAndGivesEachItsRange() {
    let rows = auditRates(
        sample(
            [],
            rates: [
                rate("notes-open", wrong: 0, of: 8, low: 0, high: 324_408),
                rate("claims", wrong: 2, of: 26, low: 21_355, high: 241_416),
                rate("not-yet", wrong: 0, of: 0, low: 0, high: 1_000_000),
                rate("release-pages", wrong: 1, of: 6, low: 30_053, high: 563_502),
            ]
        ).rates)
    #expect(
        rows.map(\.id) == ["all", "check claims", "check notes-open", "check release-pages"])
    #expect(
        rows.map(\.count) == ["3 wrong of 40", "2 wrong of 26", "0 wrong of 8", "1 wrong of 6"])
    #expect(rows[0].name == .words("All passed runs you checked"))
    #expect(rows[0].range == nil)
    #expect(rows[1].name == .words("The built-in check"))
    #expect(rows[1].about == "Shows only that nothing obviously went wrong")
    #expect(rows[1].range == "Likely between 2.1% and 24.1% of its passes are wrong")
    #expect(rows[2].name == .record(RecordText("notes-open", look: .mono)))
    #expect(rows[2].about == nil)
    #expect(rows[2].range == "Likely between 0% and 32.4% of its passes are wrong")
    #expect(
        auditRates(sample([], rates: [rate("claims", wrong: 0, of: 0, low: 0, high: 0)]).rates)
            == [])
}

@Test func aPercentIsGivenToOneDecimal() {
    #expect(auditPercent(21_355) == "2.1%")
    #expect(auditPercent(950) == "0.1%")
    #expect(auditPercent(449) == "0%")
    #expect(auditPercent(1_000_000) == "100%")
}

@Test func theAuditHasARouteLineThatNeedsTheAudit() {
    let line = ActivityRoutes.lines.first { $0.route == .audit }
    #expect(line == RouteLine(route: .audit, screens: ["Audit"], needs: ["watch", "audit"]))
}

@Test func aCheckNamedAllIsARowOfItsOwn() {
    let rows = auditRates(
        sample([], rates: [rate("all", wrong: 1, of: 4, low: 6_302, high: 805_879)]).rates)
    #expect(rows.map(\.id) == ["all", "check all"])
}
