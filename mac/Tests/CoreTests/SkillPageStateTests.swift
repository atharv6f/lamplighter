// A skill's page: its text held exactly as it came, where it was used last,
// who wrote it and since when, and after a save, what changed marked against the earlier text with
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

/// The owner's save, answered with the mark `madeUpSkill` gives.
private func save(rev: String = "rev-invoice-names") -> SkillSaved {
    SkillSaved(at: skillsAt("2026-12-09T14:20:00Z"), skillRev: Rev(rawValue: rev))
}

private func shown(
    _ read: ReadState<SkillGetReturns>, saved: SkillSaved? = nil,
    sessions: [SessionId: Session] = [:]
) throws -> SkillShown {
    let state = skillPageState(
        read, saved: saved, sessions: sessions, now: skillsNow, zone: skillsLondon)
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
    #expect(page.mayEdit)
}

@Test func aTextOfWhichOnlyTheStartCameCannotBeEdited() throws {
    let page = try shown(.loaded(answer(modelText("Name the file", cut: true))))
    #expect(!page.mayEdit)
}

@Test func theSaveIsSaidOnlyOnceTheAnswerHoldsWhatItSaved() throws {
    let edited = modelText("Name the file by its date.\nRename a file once at most.")
    // The answer from before the save, or after a later change.
    let other = try shown(.loaded(answer(edited)), saved: save(rev: "rev-saved-later"))
    #expect(other.saved == nil)
    #expect(other.goBackTo == nil)
    #expect(other.lines.map(\.mark) == [.same, .same])
}

@Test func thePageSaysWhoWroteItAndSinceWhenItReadsSo() throws {
    let page = try shown(.loaded(answer(earlierText)))
    #expect(page.name == RecordText("Invoice names"))
    #expect(page.writtenBy == .words("Lamplighter"))
    #expect(page.changed == "Changed November 23")
    #expect(!page.notTried)
    let yours = madeUpSkill("weekly-summary", author: .you, notMeasured: true)
    let first = SkillGetReturns(skill: yours, text: earlierText, versions: [], atPos: 7)
    let added = try shown(.loaded(first))
    #expect(added.writtenBy == .words("You"))
    #expect(added.changed == "Added November 23")
    #expect(added.notTried)
}

@Test func thePageSaysWhereTheSkillWasUsedLast() throws {
    let chat = SessionId(rawValue: "ses-letters")
    let use = SkillUse(session: chat, at: Time(skillsNow), asked: false)
    let used = answer(earlierText, skill: madeUpSkill("invoice-names", loaded: 6, lastUsed: use))
    // A chat the app has not read has no name to show.
    #expect(try shown(.loaded(used)).lastUse == .used("Today", in: nil, opens: .chat(chat)))
    let named = Session(
        id: chat, sessionKind: .chat, name: "Letters", beganOn: .mac, replyPlace: .mac,
        private: false, readOutside: false, mode: .auto, startedAt: Time(skillsNow),
        lastAt: Time(skillsNow), state: .idle)
    #expect(
        try shown(.loaded(used), sessions: [chat: named]).lastUse
            == .used("Today", in: .named(RecordText("Letters")), opens: .chat(chat)))
}

@Test func aSkillNobodyUsedSaysSoAndOneNotCountedSaysNothing() throws {
    let never = answer(earlierText, skill: madeUpSkill("invoice-names", loaded: 0))
    #expect(try shown(.loaded(never)).lastUse == .never)
    let notCounted = answer(earlierText, skill: madeUpSkill("invoice-names"))
    #expect(try shown(.loaded(notCounted)).lastUse == nil)
}

@Test func afterASaveTheChangedLineIsMarkedAndTheEarlierTextCanComeBack() throws {
    let edited = modelText("Name the file by its date.\nRename a file once at most.")
    let page = try shown(.loaded(answer(edited)), saved: save())
    #expect(page.lines.map(\.mark) == [.same, .removed, .added])
    #expect(
        page.saved
            == "Saved at 2:20 PM. In use from the next run, and a run that is open keeps the old text. What you changed is marked below."
    )
    #expect(page.goBackTo == Rev(rawValue: "rev-earlier"))
}

@Test func aSkillThatIsLoadingOrUnreadableSaysSo() {
    #expect(
        skillPageState(
            .loading, saved: nil, sessions: [:], now: skillsNow, zone: skillsLondon
        ).skill == .loading)
    #expect(
        skillPageState(
            .failed(.notReadable), saved: nil, sessions: [:], now: skillsNow, zone: skillsLondon
        ).skill
            == .failed(.notReadable))
}
