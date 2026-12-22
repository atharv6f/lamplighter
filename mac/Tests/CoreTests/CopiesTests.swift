// What a chat changed in its copy of a repository: whose it is, what may be
// done with it, and the acts that carry it on or delete it.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private func copyRead(_ list: [Copy], holdersKnown: Bool = true) -> ReadState<CopyListReturns> {
    .loaded(
        CopyListReturns(
            copies: list, holdersKnown: holdersKnown, rev: Rev(rawValue: "w-1"), atPos: 3))
}

@Test func aCopyIsNamedByTheChatThatWorkedInItLast() {
    let sessions = [
        madeUpChat("ses-old", "An older chat", last: memoryDaysAgo(2)),
        madeUpChat("ses-date", "Fix the failing date test"),
    ]
    let known = Dictionary(uniqueKeysWithValues: sessions.map { ($0.id, $0) })
    func title(_ copy: Copy) -> MemoryPiece { copyTitle(copy, known) }
    #expect(
        title(madeUpCopy("w1", sessions: ["ses-old", "ses-date"]))
            == .chat(.named(RecordText("Fix the failing date test"))))
    #expect(title(madeUpCopy("w2", forReview: true)) == .words(ConnectionsWords.aReview))
    #expect(
        title(madeUpCopy("w3", sessions: ["ses-gone"])) == .words(ConnectionsWords.aDeletedChat))
    #expect(title(madeUpCopy("w4", job: "job-1")) == .words(ConnectionsWords.aJob))
}

@Test func whatMayBeDoneWithACopyFollowsWhoHoldsIt() {
    let id = WorkspaceId(rawValue: "w1")
    #expect(copyUse(id, copyRead([madeUpCopy("w1")])) == .free(onlyPrivate: false))
    #expect(
        copyUse(id, copyRead([madeUpCopy("w1", isPrivate: true)])) == .free(onlyPrivate: true))
    #expect(copyUse(id, copyRead([madeUpCopy("w1", forReview: true)])) == .review)
    #expect(
        copyUse(id, copyRead([madeUpCopy("w1", heldBy: "ses-date")]))
            == .held(ConnectionsWords.copyInUse))
    #expect(
        copyUse(id, copyRead([madeUpCopy("w1")], holdersKnown: false))
            == .held(ConnectionsWords.holdersNotKnown))
    #expect(copyUse(id, copyRead([])) == .held(ConnectionsWords.copyGone))
    #expect(copyUse(id, .loading) == .loading)
    #expect(copyUse(id, .failed(.noAnswer)) == .failed(.noAnswer))
}

@MainActor @Test(.timeLimit(.minutes(1)))
func continuingSendsTheFirstMessageAndAPrivateCopyStaysPrivate()
    async
{
    let rig = ActRig(capabilities: ["link", "sessions", "coding"])
    let farEnd = await rig.link.connect()
    let acts = CopyContinue(copy: WorkspaceId(rawValue: "w3"), acts: rig.runner)
    acts.open(onlyPrivate: true)
    #expect(acts.isOpen)
    #expect(acts.isPrivate)
    acts.text = "Carry on with the date parser."
    async let sent: Void = acts.send()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("code.carry_on"))
    #expect(memoryParams(line)["workspace"] == .string("w3"))
    #expect(memoryParams(line)["private"] == .bool(true))
    #expect(memoryParams(line)["text"] == .string("Carry on with the date parser."))
    await farEnd.write(
        resultLine(
            callNumber(line),
            CodeCarryOnReturns(
                session: madeUpChat("ses-new", "Date parser"), message: ItemId(rawValue: "i-1"),
                atPos: 4)))
    await sent
    #expect(acts.carryOn?.result?.session.id == SessionId(rawValue: "ses-new"))
}

@Test func eachChangedFileSaysItsCountsAndWhatItCanDo() {
    let state = copyChangesState(
        .loaded(
            CopyChangesReturns(
                copy: madeUpCopy("w1"), commit: "tip-1",
                files: [
                    ChangedFile(
                        path: "src/dates.py", status: "modified", added: 12, removed: 3,
                        bytes: 900, canRunCode: false, changesHowShown: false),
                    ChangedFile(
                        path: "src/settings.py", status: "modified", added: 4, removed: 0,
                        bytes: 90, canRunCode: false, changesHowShown: false),
                    ChangedFile(
                        path: ".github/workflows/tests.yml", status: "modified", added: 3,
                        removed: 1, bytes: 90, canRunCode: true, changesHowShown: true),
                    ChangedFile(
                        path: "logo.png", status: "added", bytes: 4000, canRunCode: false,
                        changesHowShown: false),
                ], added: 19, removed: 4, text: memoryWords("diff", source: .harness),
                atPos: 3)))
    guard case .change(let change) = state else {
        Issue.record("The change is shown")
        return
    }
    #expect(change.files.map(\.counts) == ["+12  -3", "+4", "+3  -1", "not text"])
    #expect(change.files[2].marks == ["can run code", "changes how GitHub shows it"])
    #expect(change.commit == "tip-1")
}

@MainActor @Test(.timeLimit(.minutes(1)))
func discardingACopyCarriesItsCommitAndTheNameTheOwnerTyped()
    async
{
    let rig = ActRig(capabilities: ["link", "sessions", "coding"])
    let farEnd = await rig.link.connect()
    let discard = CopyDiscard(copy: WorkspaceId(rawValue: "site-tools-1"), acts: rig.runner)
    let change = CopyChange(
        copy: madeUpCopy("site-tools-1"), commit: "tip-shown", files: [],
        text: memoryWords("diff", source: .harness), problem: nil)
    discard.typed = "site-tools"
    #expect(!discard.nameMatches)
    await discard.discardIt(change)
    #expect(discard.discard?.state == .ready, "a name that differs sends nothing")
    discard.typed = "site-tools-1"
    #expect(discard.nameMatches)
    async let discarded: Void = discard.discardIt(change)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("copy.discard"))
    #expect(memoryParams(line)["workspace"] == .string("site-tools-1"))
    #expect(memoryParams(line)["commit"] == .string("tip-shown"))
    #expect(memoryParams(line)["name_typed"] == .string("site-tools-1"))
    await farEnd.write(resultLine(callNumber(line), CopyDiscardReturns(atPos: 4)))
    await discarded
    #expect(discard.discard?.state == .done)
}
