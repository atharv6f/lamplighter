// A suggested change's page: who proposed it and where its trial stands in
// the canvas's words, the warning for outside text, the change line by line,
// the evidence, and the presses its stage allows, with the mark of what was
// shown carried for a try or a promotion.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private func shown(
    _ answer: CandidateGetReturns = madeUpCandidateAnswer(), whole: CandidateWhole = .init(),
    attention: [AttentionEntry] = []
) throws -> CandidateShown {
    let state = candidateState(
        .loaded(answer), whole: whole, attention: attention, now: skillsNow, zone: skillsLondon)
    guard case .shown(let shown) = state.candidate else {
        Issue.record("the candidate is not shown: \(state)")
        throw CancellationError()
    }
    return shown
}

@Test func aFinishedTrialThatWaitsForTheOwnerIsSaidAsTheCanvasSaysIt() throws {
    let page = try shown(attention: [candidateReadyEntry()])
    #expect(page.title == "A new skill")
    #expect(page.target == .named(RecordText("release-notes")))
    #expect(page.proposed == "Proposed by Lamplighter on Sunday.")
    #expect(page.reason == modelText("release-watch named an older release 3 times."))
    #expect(
        page.lead
            == "Its trial finished on Tuesday at 4:40 PM, and it has waited for you since. Those runs read text from outside, so read every line."
    )
    #expect(page.presses == .promoteOrWithdraw)
    #expect(page.wait == nil)
    #expect(
        page.changeNote
            == "7 lines. No character in it is hidden. A skill the agent writes for itself is 40 lines at most."
    )
}

@Test func withoutTheOwnersEntryTheLeadDoesNotSayItWaitsForThem() throws {
    let page = try shown(madeUpCandidateAnswer(madeUpCandidate(readOutside: false)))
    #expect(page.lead == "Its trial finished on Tuesday at 4:40 PM.")
}

@Test func theEvidenceIsEachGateDecisionThenEachStagesReport() throws {
    let page = try shown()
    #expect(
        page.evidence.map(\.title) == [
            "Gate, on practice tasks", "Gate, on held-back tasks", "Rehearsal beside 5 real runs",
            "A fifth of real jobs, 20 checked runs",
        ])
    #expect(page.evidence[0].detail == "4 tasks better, none worse, 14 the same.")
    #expect(
        page.evidence[1].detail
            == "Tasks never used while the change was made. 6 tasks better, none worse, none the same."
    )
    #expect(
        page.evidence.map(\.outcome) == [
            .words("Passed"), .words("Passed"), .words("Within limits"), .words("Within limits"),
        ])
    #expect(page.evidence.allSatisfy { $0.verdict == .passed })
    #expect(
        page.wanted
            == "Its rehearsals wanted 1 action they did not get, as every outward action in a rehearsal is answered no."
    )
}

@Test func aRejectionAndAStageOutsideItsLimitsAreFailures() throws {
    let answer = madeUpCandidateAnswer()
    let failing = CandidateGetReturns(
        candidate: answer.candidate, after: answer.after,
        gate: [
            GateDecision(
                experiment: "exp-3", set: "dev", outcome: "reject", why: "worse", up: 0, down: 2,
                same: 16),
            GateDecision(
                experiment: "exp-4", set: "dev", outcome: "split_vote", why: "better", up: 1,
                down: 1, same: 16),
        ],
        reports: [
            StageReport(
                stage: "shadow", at: Time(skillsNow), withinLimits: false, why: "worse",
                runs: [RunId(rawValue: "run-1")], numbers: .object([:]), wanted: 0)
        ],
        moves: [], atPos: 41)
    let page = try shown(failing)
    #expect(page.evidence[0].detail == "No task better, 2 worse, 16 the same.")
    #expect(page.evidence[0].outcome == .words("Rejected by the gate"))
    #expect(page.evidence[0].verdict == .failed)
    // An outcome the app does not know is its own text, in mono.
    #expect(page.evidence[1].outcome == .notKnown(RecordText("split_vote", look: .mono)))
    #expect(page.evidence[1].verdict == .unclear)
    #expect(page.evidence[2].title == "Rehearsal beside 1 real run")
    #expect(page.evidence[2].detail == "Stopped: its runs did worse.")
    #expect(page.evidence[2].outcome == .words("Outside limits"))
    #expect(page.evidence[2].verdict == .failed)
    #expect(page.wanted == nil)
}

@Test func theWaitsTimeIsABandAndThePressesSayPromoteNow() throws {
    let candidate = madeUpCandidate(
        readOutside: false, promoteAfter: skillsAt("2026-12-10T16:40:00Z"))
    let page = try shown(madeUpCandidateAnswer(candidate))
    #expect(page.presses == .promoteNowOrWithdraw)
    #expect(
        page.wait?.when
            == "Will be put in use on Thursday, December 10 at 4:40 PM, unless you say no")
    #expect(
        page.foot
            == "If the wait puts it in use, the history says \"Put in use by the wait\", never \"Promoted by you\". You can still go back to the earlier version afterwards."
    )
}

@Test func eachStageOffersItsOwnPresses() throws {
    let presses = try [
        CandidateStage.suggested, .gatePassed, .shadow, .promoted, .withdrawn,
        .reverted, CandidateStage(rawValue: "frozen"),
    ]
    .map { try shown(madeUpCandidateAnswer(madeUpCandidate(stage: $0))).presses }
    #expect(
        presses == [
            .tryOrWithdraw, .promoteOrWithdraw, .promoteOrWithdraw, .none, .none, .none, .none,
        ])
}

@Test func aSuggestionWithNoTrialIsPutInUseWithoutOne() throws {
    let candidate = madeUpCandidate(stage: .suggested, readOutside: true, notMeasured: true)
    let page = try shown(
        CandidateGetReturns(
            candidate: candidate, after: releaseNotesText, gate: [], reports: [], moves: [],
            atPos: 42))
    #expect(page.presses == .putInUseOrWithdraw)
    #expect(
        page.lead
            == "It isn't in use yet, and there's no trial for it. Those runs read text from outside, so read every line."
    )
    #expect(page.foot == nil)
    // Once it is on its way or away, its stage says the presses.
    let away = madeUpCandidate(stage: .withdrawn, notMeasured: true)
    #expect(try shown(madeUpCandidateAnswer(away)).presses == .none)
}

@Test func aTrialNotStartedSaysSoWithoutTheOutsideWarningWhenItReadNone() throws {
    let candidate = madeUpCandidate(stage: .suggested, readOutside: false)
    let answer = CandidateGetReturns(
        candidate: candidate, after: releaseNotesText, gate: [], reports: [], moves: [],
        atPos: 42)
    let page = try shown(answer)
    #expect(page.lead == "Its trial has not started.")
    // With no move saved, the day is the stage's.
    #expect(page.proposed == "Proposed by Lamplighter on Tuesday.")
    #expect(page.evidence.isEmpty)
}

@Test func aChangeToASkillShowsTakenOutLinesBeforeWhatTookTheirPlace() throws {
    let before = modelText("Keep this.\nOld line.\nKeep that.")
    let after = modelText("Keep this.\nNew line.\nKeep that.")
    let page = try shown(madeUpCandidateAnswer(after: after, before: before))
    #expect(page.title == "A change to a skill")
    #expect(page.changeLabel == "The exact change, against the version in use")
    #expect(page.change.map(\.mark) == [.same, .removed, .added, .same])
    #expect(page.change.map(\.text.text) == ["Keep this.", "Old line.", "New line.", "Keep that."])
}

@Test func aCutChangeSaysOnlyItsStartWasReadUntilTheWholeIsIn() throws {
    let cut = modelText("name: release-notes\ndescription: How", cut: true)
    let start = try shown(madeUpCandidateAnswer(after: cut))
    #expect(start.change.count == 2)
    #expect(
        start.changeNote
            == "2 lines. No character in it is hidden. A skill the agent writes for itself is 40 lines at most. Only its start could be read, so read the rest before you promote it."
    )
    let whole = try shown(
        madeUpCandidateAnswer(after: cut), whole: CandidateWhole(after: releaseNotesText))
    #expect(whole.change.count == 7)
    #expect(whole.change.allSatisfy { $0.mark == .added })
}

@Test func aCutVersionInUseIsComparedWholeOnceRead() throws {
    let before = modelText("Keep this.\nOld line.", cut: true)
    let wholeBefore = modelText("Keep this.\nOld line.\nKeep that.")
    let after = modelText("Keep this.\nNew line.\nKeep that.")
    let answer = madeUpCandidateAnswer(after: after, before: before)
    let start = try shown(answer)
    #expect(
        start.changeNote.text.hasSuffix(
            "Only the start of the version in use could be read, so the lines past it show as added."
        ))
    let whole = try shown(answer, whole: CandidateWhole(before: wholeBefore))
    #expect(whole.change.map(\.mark) == [.same, .removed, .added, .same])
    #expect(!whole.changeNote.text.contains("version in use could be read"))
}

@Test func hiddenCharactersAreSaidInTheNote() throws {
    let hidden = modelText(
        "Name the file\u{200B} by its date.", unseen: [Unseen(start: 13, end: 14, name: "ZWSP")])
    let page = try shown(madeUpCandidateAnswer(after: hidden))
    #expect(
        page.changeNote
            == "1 line. It holds characters that do not show, and each is spelled out where it stands. A skill the agent writes for itself is 40 lines at most."
    )
}

@Test func thePageCarriesTheMarkOfTheCandidateAsShown() throws {
    let page = try shown()
    #expect(page.id == ConfigId(rawValue: "cfg-release-notes"))
    #expect(page.candidateRev == Rev(rawValue: "rev-cfg-release-notes-share"))
}

@Test func aCandidateIsLoadingThenFailsAsItsReadDoes() {
    let loading = candidateState(
        .loading, whole: .init(), attention: [], now: skillsNow, zone: skillsLondon)
    #expect(loading.candidate == .loading)
    let failed = candidateState(
        .failed(.notReadable), whole: .init(), attention: [], now: skillsNow, zone: skillsLondon)
    #expect(failed.candidate == .failed(.notReadable))
}
