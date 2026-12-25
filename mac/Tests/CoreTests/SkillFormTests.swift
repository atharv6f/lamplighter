// The form for a skill written by hand: each field's rule, the characters
// the owner cannot see counted and taken out, and the save that carries the
// mark of the text the edit started from.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

private func shownSkill() -> SkillShown {
    SkillShown(
        id: SkillName(rawValue: "invoice-names"), name: RecordText("Invoice names"),
        description: modelText("How to name an invoice file."), lines: [], lastUse: .never,
        writtenBy: SkillsWords.writtenBy.shown(.you), notTried: false, changed: nil,
        text: modelText("Name the file by its date."),
        saved: nil, goBackTo: nil, skillRev: Rev(rawValue: "rev-shown"), mayEdit: true)
}

@Test func aNameIsSmallLettersDigitsAndHyphensUpTo64() {
    #expect(skillNameProblem("") == "A skill needs a name.")
    #expect(skillNameProblem("trip-plans-2") == nil)
    #expect(
        skillNameProblem("Trip plans")
            == "Use only small letters, digits and hyphens, such as trip-plans-2026.")
    #expect(skillNameProblem(String(repeating: "a", count: 64)) == nil)
    #expect(
        skillNameProblem(String(repeating: "a", count: 65)) == "A name is at most 64 characters.")
}

@Test func theOneLineSaysSomethingOnOneLine() {
    #expect(skillDescriptionProblem("  ") == "A skill needs its one line.")
    #expect(skillDescriptionProblem("How to plan.\nAnd more.") == "One line only.")
    #expect(skillDescriptionProblem(String(repeating: "a", count: 1_024)) == nil)
    #expect(
        skillDescriptionProblem(String(repeating: "a", count: 1_025))
            == "One line is at most 1,024 characters.")
}

@MainActor @Test func anEditStartsFromTheSkillsWordsWithItsNameFixed() {
    let form = SkillForm(editing: shownSkill(), with: nil)
    #expect(form.nameIsFixed)
    #expect(form.name == "invoice-names")
    #expect(form.description == "How to name an invoice file.")
    #expect(form.instructions == "Name the file by its date.")
    #expect(form.maySave)
    form.instructions = " \n"
    #expect(!form.maySave)
}

@MainActor @Test func hiddenCharactersAreCountedAndTakenOutButLineBreaksStay() {
    let form = SkillForm(writingWith: nil)
    form.description = "How\u{200B} to plan."
    form.instructions = "Plan\u{202E} it.\n\tThen go."
    #expect(form.unseenCount == 2)
    form.removeUnseen()
    #expect(form.unseenCount == 0)
    #expect(form.description == "How to plan.")
    #expect(form.instructions == "Plan it.\n\tThen go.")
}

@MainActor @Test(.timeLimit(.minutes(1))) func anEditsSaveCarriesTheMarkOfTheTextItStartedFrom()
    async
{
    let rig = ActRig(capabilities: ["link", "skills"])
    let farEnd = await rig.link.connect()
    let form = SkillForm(editing: shownSkill(), with: rig.runner)
    form.instructions = "Name the file by its date and sender."
    async let saved: Void = form.pressSave()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("skill.save"))
    #expect(params(line)["name"] == .string("invoice-names"))
    #expect(params(line)["text"] == .string("Name the file by its date and sender."))
    #expect(params(line)["skill_rev"] == .string("rev-shown"))
    await farEnd.write(
        resultLine(
            callNumber(line), SkillSaveReturns(skill: madeUpSkill("invoice-names"), atPos: 9)))
    await saved
    #expect(form.save?.result != nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aFormThatBreaksARuleSendsNothing() async {
    let rig = ActRig(capabilities: ["link", "skills"])
    let farEnd = await rig.link.connect()
    let form = SkillForm(writingWith: rig.runner)
    form.name = "Trip plans"
    form.description = "How to plan a trip."
    form.instructions = "Book the train first."
    #expect(!form.maySave)
    await form.pressSave()
    #expect(form.save?.state == .ready)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSkillNoJobUsesGoesAtOnce() async {
    let rig = ActRig(capabilities: ["link", "skills"])
    let farEnd = await rig.link.connect()
    let form = SkillForm(editing: shownSkill(), with: rig.runner)
    async let pressed: Void = form.askToRemove(stops: nil)
    let sent = await sentCall(farEnd)
    #expect(sent["method"] == .string("skill.remove"))
    #expect(!form.isAskingToRemove)
    await farEnd.write(
        refusalLine(callNumber(sent), madeUpRefusal("no_such", kind: .invalidInput)))
    await pressed
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aSkillAJobUsesGoesOnlyAfterTheQuestion() async {
    let rig = ActRig(capabilities: ["link", "skills"])
    let farEnd = await rig.link.connect()
    let form = SkillForm(editing: shownSkill(), with: rig.runner)
    await form.askToRemove(stops: JobsLine("The job uses it."))
    #expect(form.isAskingToRemove)
    #expect(form.remove?.state == .ready)
    #expect(await rig.link.nextIsOnlyARead(farEnd))

    async let removed: Void = form.removeIt()
    let sent = await sentCall(farEnd)
    #expect(sent["method"] == .string("skill.remove"))
    #expect(!form.isAskingToRemove)
    await farEnd.write(
        refusalLine(callNumber(sent), madeUpRefusal("no_such", kind: .invalidInput)))
    await removed
}

@MainActor @Test func saveAndRemoveSayWhyTheyAreOff() {
    let reading = SkillForm(editing: shownSkill(), with: nil)
    #expect(reading.whySaveIsOff == ActWords.notRunning)
    #expect(reading.whyRemoveIsOff == ActWords.notRunning)

    let rig = ActRig(capabilities: ["link", "skills"])
    let form = SkillForm(writingWith: rig.runner)
    #expect(form.whySaveIsOff == "A skill needs a name.")
    form.name = "trip-plans"
    #expect(form.whySaveIsOff == "A skill needs its one line.")
    form.description = "How to plan a trip."
    #expect(form.whySaveIsOff == "A skill needs its instructions.")
    form.instructions = "Book the train first."
    #expect(form.whySaveIsOff == nil)
    #expect(form.maySave)
}

@MainActor @Test func aWrongFieldIsMarkedAndSaysWhatIsWrongOnlyOnceSomethingIsTyped() {
    let form = SkillForm(writingWith: nil)
    #expect(
        form.nameNote == SkillFieldNote(words: "Small letters, digits and hyphens.", isWrong: false)
    )
    #expect(!form.descriptionNote.isWrong)
    form.name = "Trip Plans 2026!"
    #expect(
        form.nameNote
            == SkillFieldNote(
                words: "Use only small letters, digits and hyphens, such as trip-plans-2026.",
                isWrong: true))
    form.name = "trip-plans"
    #expect(!form.nameNote.isWrong)
    form.description = "How to plan.\nAnd more."
    #expect(form.descriptionNote == SkillFieldNote(words: "One line only.", isWrong: true))
}

@MainActor @Test func saveSaysWhyItIsOffFieldByFieldFromTheTop() {
    let form = SkillForm(writingWith: nil)
    #expect(form.saveIsOffBecause == "A skill needs a name.")
    form.name = "Trip plans"
    #expect(
        form.saveIsOffBecause
            == "Use only small letters, digits and hyphens, such as trip-plans-2026.")
    form.name = "trip-plans"
    #expect(form.saveIsOffBecause == "A skill needs its one line.")
    form.description = "How to plan a trip."
    #expect(form.saveIsOffBecause == "A skill needs its instructions.")
    form.instructions = "Book the train first."
    #expect(form.saveIsOffBecause == nil)
    #expect(form.maySave)
}
