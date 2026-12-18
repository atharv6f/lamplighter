// The page "Skills": what stands at the right of each row, the line of a
// skill being tried, a skill left out at the top with its reason, and the
// page each row opens.

import LinkRecords
import Testing
import Words

@testable import Core

private func rows(_ skills: [Skill], candidates: [Candidate] = []) throws -> [SkillsRow] {
    let state = skillsListState(
        skills: .loaded(SkillListReturns(skills: skills, rev: Rev(rawValue: "s"), atPos: 1)),
        candidates: .loaded(
            CandidateListReturns(candidates: candidates, rev: Rev(rawValue: "c"), atPos: 1)))
    guard case .shown(let rows) = state.skills else {
        Issue.record("the skills are not shown: \(state)")
        throw CancellationError()
    }
    return rows
}

@Test func eachRowSaysWhoWroteItOrWhereItStands() throws {
    let list = try rows([
        madeUpSkill("invoice-names"),
        madeUpSkill("weekly-summary", author: .you),
        madeUpSkill("quick-notes", author: .you, notMeasured: true),
        madeUpSkill("trip-plans", state: .suggested, candidate: "cfg-trip"),
    ])
    #expect(
        list.map(\.tag) == [
            .said(.words("By Lamplighter")), .said(.words("Yours")),
            .said(.words("Not measured")), .said(.words("Suggested")),
        ])
    #expect(list.map(\.stage) == [nil, nil, nil, "Suggested: its trial has not started."])
}

@Test func aSkillWaitingForItsPromotionOpensTheSuggestionAndSaysSo() throws {
    let list = try rows(
        [madeUpSkill("release-notes", state: .waiting, candidate: "cfg-release-notes")],
        candidates: [madeUpCandidate()])
    #expect(list[0].tag == .waitsForYou)
    #expect(list[0].opens == .candidate(ConfigId(rawValue: "cfg-release-notes")))
    #expect(
        list[0].stage
            == "Being tried: its trial is done, and it waits for your promotion in Activity. It was written after its chat read text from outside."
    )
}

@Test func aSkillOnTrialSaysItsCandidatesStage() throws {
    let list = try rows(
        [madeUpSkill("release-notes", state: .onTrial, candidate: "cfg-release-notes")],
        candidates: [madeUpCandidate(stage: .shadow, readOutside: false)])
    #expect(list[0].stage == "Being tried: in a rehearsal beside real runs.")
    #expect(list[0].tag == .said(.words("Being tried")))
}

@Test func aSkillInUseOpensItsOwnPageEvenWithACandidateOfItsOwn() throws {
    let list = try rows([madeUpSkill("invoice-names", candidate: "cfg-old")])
    #expect(list[0].opens == .skill(SkillName(rawValue: "invoice-names")))
}

@Test func aSkillLeftOutComesFirstWithTheServicesReason() throws {
    let list = try rows([
        madeUpSkill("invoice-names"),
        madeUpSkill("broken-one", state: .leftOut, problem: "Its one line is missing."),
    ])
    #expect(list.map(\.name) == [RecordText("broken-one"), RecordText("invoice-names")])
    #expect(list[0].problem == modelText("Its one line is missing."))
    #expect(list[0].tag == .said(.words("Left out")))
    #expect(list[1].problem == nil)
}

@Test func aStateTheAppDoesNotKnowIsItsOwnTextInMono() throws {
    let list = try rows([madeUpSkill("odd-one", state: SkillState(rawValue: "paused"))])
    #expect(list[0].tag == .said(.notKnown(RecordText("paused", look: .mono))))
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
            == "No skills yet. New skill opens a chat: say what Lamplighter should learn, and it writes the skill."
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
