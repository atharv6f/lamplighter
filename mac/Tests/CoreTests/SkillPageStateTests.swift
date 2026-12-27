// A skill's page: its text held exactly as it came, how many chats used it,
// whether it is on, where one from someone else came from and what it can
// reach, and after a save, what changed marked against the earlier text with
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
        skill: skill, text: text, files: [], websites: [outsideText("example.com")],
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
    _ read: ReadState<SkillGetReturns>, saved: SkillSaved? = nil
) throws -> SkillShown {
    let state = skillPageState(read, saved: saved, zone: skillsLondon)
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

@Test func thePageSaysHowManyChatsUsedTheSkill() throws {
    func used(_ skill: Skill) throws -> AppWords? {
        try shown(.loaded(answer(earlierText, skill: skill))).used
    }
    #expect(try used(madeUpSkill("a", loaded: 6, chats: 3)) == "Used in 3 chats")
    #expect(try used(madeUpSkill("a", loaded: 1, chats: 1)) == "Used in 1 chat")
    #expect(try used(madeUpSkill("a", loaded: 0, chats: 0)) == "Not used yet")
    // Jobs alone used it, so "Not used yet" would be wrong.
    #expect(try used(madeUpSkill("a", loaded: 4, chats: 0)) == "Used by jobs, not in a chat yet")
    // One the service does not count says nothing.
    #expect(try used(madeUpSkill("a")) == nil)
}

@Test func thePageShowsWhetherTheSkillIsOn() throws {
    #expect(try shown(.loaded(answer(earlierText))).on)
    #expect(try !shown(.loaded(answer(earlierText, skill: madeUpSkill("a", on: false)))).on)
}

@Test func onlyASkillFromSomeoneElseSaysWhereItCameFromAndWhatItCanReach() throws {
    #expect(try shown(.loaded(answer(earlierText))).outside == nil)
    let theirs = madeUpSkill(
        "meeting-notes", author: .someoneElse, cameFrom: "github.com/open-skills",
        writtenBy: "Lena Park")
    let outside = try #require(try shown(.loaded(answer(earlierText, skill: theirs))).outside)
    #expect(outside.cameFrom == outsideText("github.com/open-skills"))
    #expect(outside.writtenBy == outsideText("Lena Park"))
    #expect(outside.toldEveryChat == theirs.description)
    #expect(outside.websites == [outsideText("example.com")])
}

@Test func anEarlierVersionSaysItsTimeAndWhatGoingBackChanges() throws {
    let inUse = modelText("Name the file by its date.\nRename a file once at most.")
    let page = try shown(.loaded(answer(inUse)))
    let version = try #require(page.versions.first)
    #expect(skillVersionTime(version, zone: skillsLondon) == "November 23 at 9:00 AM")
    let lines = skillVersionLines(version, inUse: page.text)
    #expect(lines.map(\.mark) == [.same, .removed, .added])
    #expect(lines[1].text.text == "Rename a file once at most.")
    #expect(lines[2].text.text == "Never rename a file twice.")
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
        skillPageState(.loading, saved: nil, zone: skillsLondon).skill == .loading)
    #expect(
        skillPageState(.failed(.notReadable), saved: nil, zone: skillsLondon).skill
            == .failed(.notReadable))
}
