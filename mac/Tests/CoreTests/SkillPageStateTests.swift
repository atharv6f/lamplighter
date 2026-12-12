// A skill's page: its text held exactly as it came, who wrote it and since
// when, and after a save, what changed marked against the earlier text with
// the way back to it.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private let earlierText = modelText("Name the file by its date.\nNever rename a file twice.")

private func answer(_ text: MarkedText, skill: Skill = madeUpSkill("invoice-names", loaded: 6))
    -> SkillGetReturns
{
    SkillGetReturns(
        skill: skill, text: text,
        versions: [
            SkillVersion(
                skillRev: Rev(rawValue: "rev-earlier"),
                savedAt: Time(skillsAt("2026-11-23T09:00:00Z")),
                author: .lamplighter, text: earlierText)
        ],
        atPos: 7)
}

private func shown(_ read: ReadState<SkillGetReturns>, savedAt: Date? = nil) throws -> SkillShown {
    let state = skillPageState(read, savedAt: savedAt, zone: skillsLondon)
    guard case .shown(let shown) = state.skill else {
        Issue.record("the skill is not shown: \(state)")
        throw CancellationError()
    }
    return shown
}

@Test func theSkillsTextIsHeldAsItCame() throws {
    // A hidden character and a line break, both as the service sent them.
    let text = modelText(
        "Name the file\u{200B} by its date.\nNever rename a file twice.",
        unseen: [Unseen(start: 13, end: 14, name: "ZERO WIDTH SPACE")])
    let page = try shown(.loaded(answer(text)))
    #expect(page.text == text)
    #expect(page.lines.map(\.mark) == [.same, .same])
    #expect(page.lines[0].text.unseen == [Unseen(start: 13, end: 14, name: "ZERO WIDTH SPACE")])
    #expect(page.saved == nil)
    #expect(page.goBackTo == nil)
    #expect(page.skillRev == Rev(rawValue: "rev-invoice-names"))
}

@Test func theNoteSaysWhoWroteItSinceWhenAndHowOftenItWasLoaded() throws {
    let page = try shown(.loaded(answer(earlierText)))
    #expect(page.note == "Written by Lamplighter. In use since 23 November. Loaded in 6 runs.")
    let yours = madeUpSkill("weekly-summary", author: .you, notMeasured: true, loaded: 1)
    #expect(
        try shown(.loaded(answer(earlierText, skill: yours))).note
            == "Written by you. In use since 23 November. Not measured: it was put in use without a trial. Loaded in 1 run."
    )
}

@Test func afterASaveTheChangedLineIsMarkedAndTheEarlierTextCanComeBack() throws {
    let edited = modelText("Name the file by its date.\nRename a file once at most.")
    let page = try shown(.loaded(answer(edited)), savedAt: skillsAt("2026-12-09T14:20:00Z"))
    #expect(page.lines.map(\.mark) == [.same, .removed, .added])
    #expect(
        page.saved
            == "Saved at 14:20. In use from the next run, and a run that is open keeps the old text. What you changed is marked below."
    )
    #expect(page.goBackTo == Rev(rawValue: "rev-earlier"))
}

@Test func aSkillThatIsLoadingOrUnreadableSaysSo() {
    #expect(skillPageState(.loading, savedAt: nil, zone: skillsLondon).skill == .loading)
    #expect(
        skillPageState(.failed(.notReadable), savedAt: nil, zone: skillsLondon).skill
            == .failed(.notReadable))
}
