// The page "Skills": a card for each skill that waits and why, a tile for
// each one that works, and the page each of them opens.

import LinkRecords
import Testing
import Words

@testable import Core

private func shelf(_ skills: [Skill], candidates: [Candidate] = []) throws -> SkillsShelf {
    let state = skillsListState(
        skills: .loaded(SkillListReturns(skills: skills, rev: Rev(rawValue: "s"), atPos: 1)),
        candidates: .loaded(
            CandidateListReturns(candidates: candidates, rev: Rev(rawValue: "c"), atPos: 1)))
    guard case .shown(let shelf) = state.skills else {
        Issue.record("the skills are not shown: \(state)")
        throw CancellationError()
    }
    return shelf
}

@Test func aSkillInUseIsATileWithItsNameInWordsThatOpensItsPage() throws {
    let shelf = try shelf([
        madeUpSkill("invoice-names", candidate: "cfg-old"),
        madeUpSkill("weekly-summary", author: .you),
    ])
    #expect(shelf.cards.isEmpty)
    #expect(shelf.tiles.map(\.name) == [RecordText("Invoice names"), RecordText("Weekly summary")])
    #expect(shelf.tiles.first?.opens == .skill(SkillName(rawValue: "invoice-names")))
    #expect(shelf.tiles.first?.description == modelText("How to do one made-up thing."))
    #expect(shelf.tiles.map(\.standing) == [nil, nil])
}

@Test func aSkillTurnedOffKeepsItsTileAndSaysSo() throws {
    let shelf = try shelf([madeUpSkill("weekly-summary", author: .you, on: false)])
    #expect(shelf.tiles.first?.standing == .words("Off"))
    #expect(shelf.tiles.first?.opens == .skill(SkillName(rawValue: "weekly-summary")))
}

@Test func aSkillBeingTriedIsATileThatSaysSoAndOpensItsTrial() throws {
    let shelf = try shelf(
        [madeUpSkill("release-notes", state: .onTrial, candidate: "cfg-release-notes")])
    #expect(shelf.tiles.first?.standing == .words("Being tried"))
    #expect(shelf.tiles.first?.opens == .candidate(ConfigId(rawValue: "cfg-release-notes")))
}

@Test func aSuggestionAndADoneTrialAreCardsThatOpenTheChange() throws {
    let shelf = try shelf(
        [
            madeUpSkill("invoice-names"),
            madeUpSkill("trip-plans", state: .suggested, candidate: "cfg-trip"),
            madeUpSkill("release-notes", state: .waiting, candidate: "cfg-release-notes"),
        ],
        candidates: [madeUpCandidate(readOutside: true)])
    #expect(shelf.tiles.map(\.name) == [RecordText("Invoice names")])
    #expect(
        shelf.cards.map(\.why) == [
            .words("Suggested. It hasn't been tried yet."),
            .words("Its trial is done, and it needs your OK."),
        ])
    #expect(
        shelf.cards.map(\.opens) == [
            .candidate(ConfigId(rawValue: "cfg-trip")),
            .candidate(ConfigId(rawValue: "cfg-release-notes")),
        ])
    // The mark comes from the skill or from the change it is part of.
    #expect(shelf.cards.map(\.readOutside) == [false, true])
}

@Test func aSkillLeftOutSaysTheServicesReasonAndOpensNothing() throws {
    let shelf = try shelf([
        madeUpSkill("broken-one", state: .leftOut, problem: "Its one line is missing.")
    ])
    #expect(shelf.tiles.isEmpty)
    #expect(shelf.cards.first?.detail == modelText("Its one line is missing."))
    #expect(shelf.cards.first?.why == .words("It isn't in use, because its file breaks a rule."))
    #expect(shelf.cards.first?.opens == nil)
}

@Test func aStateTheAppDoesNotKnowIsItsOwnTextInMono() throws {
    let shelf = try shelf([madeUpSkill("odd-one", state: SkillState(rawValue: "paused"))])
    #expect(shelf.tiles.first?.standing == .notKnown(RecordText("paused", look: .mono)))
}

@Test func thePageWaitsForBothReads() {
    let skills = SkillListReturns(skills: [], rev: Rev(rawValue: "s"), atPos: 1)
    #expect(skillsListState(skills: .loaded(skills), candidates: .loading).skills == .loading)
    #expect(
        skillsListState(skills: .loaded(skills), candidates: .failed(.notReadable)).skills
            == .failed(.notReadable))
}

@Test func anEmptyListSaysThereIsNoSkillYetAndALoadingOneSaysNothing() throws {
    let empty = skillsListState(
        skills: .loaded(SkillListReturns(skills: [], rev: Rev(rawValue: "s"), atPos: 1)),
        candidates: .loaded(
            CandidateListReturns(candidates: [], rev: Rev(rawValue: "c"), atPos: 1)))
    #expect(
        empty.noSkills
            == "No skills yet. Say in a chat how you like something done, and it can be saved as one."
    )
    let loading = skillsListState(skills: .loading, candidates: .loading)
    #expect(loading.noSkills == nil)
    let one = skillsListState(
        skills: .loaded(
            SkillListReturns(
                skills: [madeUpSkill("invoice-names")], rev: Rev(rawValue: "s"), atPos: 1)),
        candidates: .loaded(
            CandidateListReturns(candidates: [], rev: Rev(rawValue: "c"), atPos: 1)))
    #expect(one.noSkills == nil)
}
