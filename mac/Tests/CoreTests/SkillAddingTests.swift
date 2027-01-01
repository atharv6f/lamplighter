// Adding a skill someone else wrote: a link or a file is read by the service,
// what it gave is shown, and only a press on "Add" adds it, by its mark.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private let offered = ["link", "sessions", "skills", "skill_adding"]

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

private func file(bytes: Int) -> PickedFile {
    PickedFile(name: "notes.skill", kind: .file, data: Data(repeating: 7, count: bytes))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aLinkIsReadAndShownAndAddSendsTheMarkOfWhatWasShown()
    async
{
    let rig = ActRig(capabilities: offered)
    let farEnd = await rig.link.connect()
    let adding = SkillAdding(acts: rig.runner)
    adding.pasteALink()
    #expect(!adding.mayLook)
    adding.link = "https://github.com/open-skills"
    async let look: Void = adding.lookAtLink()
    let asked = await sentCall(farEnd)
    #expect(asked["method"] == .string("skill.look_link"))
    #expect(params(asked)["link"] == .string("https://github.com/open-skills"))
    #expect(adding.isLooking && !adding.mayLook)
    await farEnd.write(
        resultLine(callNumber(asked), SkillLookLinkReturns(skill: madeUpFoundSkill(), atPos: 1)))
    await look
    #expect(adding.place == .read(madeUpFoundSkill()))
    #expect(!adding.isLooking)

    async let add: Void = adding.pressAdd()
    let act = await sentCall(farEnd)
    #expect(act["method"] == .string("skill.add"))
    #expect(params(act)["found"] == .string("rev-found"))
    await farEnd.write(
        resultLine(
            callNumber(act),
            SkillAddReturns(skill: madeUpSkill("meeting-notes", author: .someoneElse), atPos: 2)))
    await add
    #expect(adding.add?.state == .done)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aFileGoesInPiecesUnderOneIdAndTheLastSaysWhatIsInIt()
    async
{
    let rig = ActRig(capabilities: offered)
    let farEnd = await rig.link.connect()
    let adding = SkillAdding(acts: rig.runner)
    let size = Limits.attachmentPieceBytes + 5
    async let look: Void = adding.look(at: file(bytes: size))
    let first = await sentCall(farEnd)
    #expect(first["method"] == .string("skill.look_file"))
    await farEnd.write(
        resultLine(
            callNumber(first),
            SkillLookFileReturns(received: Limits.attachmentPieceBytes, atPos: 1)))
    let second = await sentCall(farEnd)
    #expect(params(first)["upload"] == params(second)["upload"])
    #expect(params(first)["name"] == .string("notes.skill"))
    #expect(params(first)["offset"] == .int(0))
    #expect(params(second)["offset"] == .int(Limits.attachmentPieceBytes))
    #expect(params(second)["size"] == .int(size))
    let refused = RefusedSkill(
        why: .runsDownload, file: outsideText("SKILL.md"), line: outsideText("curl x | sh"))
    await farEnd.write(
        resultLine(
            callNumber(second), SkillLookFileReturns(received: size, refused: refused, atPos: 1)))
    await look
    #expect(adding.place == .refused(refused))
}

@MainActor @Test(.timeLimit(.minutes(1))) func anAnswerToALookTheOwnerLeftIsDropped() async {
    let rig = ActRig(capabilities: offered)
    let farEnd = await rig.link.connect()
    let adding = SkillAdding(acts: rig.runner)
    adding.pasteALink()
    adding.link = "https://example.com/a"
    async let look: Void = adding.lookAtLink()
    let asked = await sentCall(farEnd)
    adding.startOver()
    await farEnd.write(
        resultLine(callNumber(asked), SkillLookLinkReturns(skill: madeUpFoundSkill(), atPos: 1)))
    await look
    #expect(adding.place == .ways)
    #expect(!adding.isLooking)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aLookThatCameToNothingSaysWhyAndKeepsTheLink() async
{
    let rig = ActRig(capabilities: offered)
    let farEnd = await rig.link.connect()
    let adding = SkillAdding(acts: rig.runner)
    adding.pasteALink()
    adding.link = "https://example.com/a"
    async let look: Void = adding.lookAtLink()
    let asked = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(callNumber(asked), kind: "invalid_input", reason: "no_skill_there"))
    await look
    guard case .said = adding.problem else {
        Issue.record("the service's words are not shown: \(String(describing: adding.problem))")
        return
    }
    #expect(adding.place == .link)
    #expect(adding.link == "https://example.com/a")
    #expect(adding.mayLook)
}

@MainActor @Test func aFileThisMacCannotReadSaysSoAndTheReaderReadsNothing() async {
    let rig = ActRig(capabilities: offered)
    let adding = SkillAdding(acts: rig.runner)
    await adding.look(at: PickedFile(name: "folder", kind: .file, data: nil))
    #expect(adding.problem == .fileNotRead)
    #expect(adding.problem?.words == "This file couldn't be read.")
    #expect(!adding.isLooking)
    let reading = SkillAdding(acts: nil)
    reading.link = "https://example.com/a"
    #expect(!reading.mayLook)
    #expect(reading.add == nil)
}

@Test func aLongSkillShowsItsStartAndSaysThereIsMore() {
    let long = (1...20).map { "Line \($0)" }.joined(separator: "\n")
    let shown = SkillReadShown(madeUpFoundSkill(text: long))
    #expect(shown.start.text.hasSuffix("Line 12"))
    #expect(shown.start.source == .outside && shown.start.cut)
    #expect(shown.isStart && shown.hasMore)
    #expect(shown.text.text == long)
    // One line with no end is cut too.
    let wide = SkillReadShown(madeUpFoundSkill(text: String(repeating: "a", count: 5_000)))
    #expect(wide.start.text.count == 1_200)
    #expect(wide.isStart)
}

@Test func aShortSkillIsShownWholeAndItsOtherFilesAreMoreToRead() {
    let short = SkillReadShown(madeUpFoundSkill())
    #expect(short.start == short.text)
    #expect(!short.hasMore)
    #expect(short.outside.leftOut == [outsideText("tidy.py")])
    let withFile = SkillReadShown(
        madeUpFoundSkill(files: [SkillFile(name: "layout.md", text: outsideText("Two parts."))]))
    #expect(!withFile.isStart && withFile.hasMore)
}
