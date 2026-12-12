// A push's body on its card: the yes waits until the whole change is on the
// card, a read for a replaced question counts for nothing, a change that
// cannot be read takes no yes, and the change's lines are told apart as
// `git diff` writes them.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing
import Words

private let beforeItCloses = Date(timeIntervalSince1970: 1_796_854_504)

private func cutChange(_ text: String) -> Json {
    .object([
        "text": .string(text), "source": .string("model"), "unseen": .array([]),
        "cut": .bool(true), "whole": .object(["id": .string("made-up-blob"), "bytes": .int(900)]),
    ])
}

/// A push question, a minute after the rig's clock starts, with the start
/// of its change cut.
private func push(_ fields: [String: Json] = [:]) -> Question {
    let file: Json = .object([
        "path": .string("made-up/workflow.yml"), "status": .string("modified"),
        "added": .int(3), "removed": .int(1), "bytes": .int(240),
        "can_run_code": .bool(true), "changes_how_shown": .bool(false),
    ])
    let given: [String: Json] = [
        "expires_at": .string("2026-12-09T22:16:04Z"), "level": .string("press"),
        "changed_files": .array([file]), "change": cutChange("+made-up first line\n"),
    ]
    return MadeUp.question(
        "made-up-question", session: "made-up-session",
        with: fields.merging(given) { field, _ in field })
}

private let wholeChange = MarkedText(
    text: "+made-up first line\n+made-up last line\n", source: .model, unseen: [], cut: false)

@MainActor @Test(.timeLimit(.minutes(1))) func pushCardEnablesYesOnlyWhenTheWholeChangeIsOnIt()
    async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let body = QuestionsPushBody(question: push(), client: rig.link.client)
    let card = rig.card(push(), parts: [.change: body])
    await rig.arm(card)
    #expect(!body.isWhole)
    #expect(card.controls(.yes, pick: nil, now: beforeItCloses).yes == .notWhole)
    async let seen: Void = body.seeAllOfIt()
    let read = await sentCall(farEnd)
    #expect(read["method"] == .string("record.blob"))
    await farEnd.write(
        resultLine(callNumber(read), RecordBlobReturns(text: wholeChange, atPos: 1)))
    await seen
    #expect(body.change == wholeChange)
    #expect(body.isWhole)
    #expect(card.controls(.yes, pick: nil, now: beforeItCloses).yes == .enabled)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReadForAReplacedPushQuestionCountsForNothing()
    async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let body = QuestionsPushBody(question: push(), client: rig.link.client)
    let card = rig.card(push(), parts: [.change: body])
    async let seen: Void = body.seeAllOfIt()
    let read = await sentCall(farEnd)
    let newer = push([
        "shown": .string("made-up-new-hash"), "change": cutChange("+made-up other line\n"),
    ])
    card.update(newer)
    await farEnd.write(
        resultLine(callNumber(read), RecordBlobReturns(text: wholeChange, atPos: 1)))
    await seen
    #expect(body.change == newer.change)
    #expect(!body.isWhole)
    await rig.arm(card)
    #expect(card.controls(.yes, pick: nil, now: beforeItCloses).yes == .notWhole)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPushWhoseChangeCannotBeReadTakesNoYes() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let body = QuestionsPushBody(question: push(), client: rig.link.client)
    let card = rig.card(push(), parts: [.change: body])
    await rig.arm(card)
    async let seen: Void = body.seeAllOfIt()
    let read = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(read), kind: "invalid_input", reason: "no_such"))
    await seen
    #expect(body.cannotReadWhole)
    #expect(card.controls(.yes, pick: nil, now: beforeItCloses).yes == .cannotReadWhole)
    // A new record is drawn from its start, and may be read again, so the
    // failed read no longer refuses the yes.
    card.update(push(["shown": .string("made-up-new-hash")]))
    #expect(!body.cannotReadWhole)
    await rig.arm(card)
    #expect(card.controls(.yes, pick: nil, now: beforeItCloses).yes == .notWhole)
}

@Test func questionsChangeLinesTellTheKindsApartAsGitDiffWritesThem() {
    let diff = """
        diff --git a/made-up.py b/made-up.py
        index 1111111..2222222 100644
        --- a/made-up.py
        +++ b/made-up.py
        @@ -1,3 +1,3 @@
         def made_up():
        -    return 1
        +    return 2
        \\ No newline at end of file

        """
    let lines = questionsChangeLines(
        MarkedText(text: diff, source: .model, unseen: [], cut: false))
    #expect(
        lines.map(\.kind) == [.head, .head, .head, .head, .head, .kept, .removed, .added, .head])
    #expect(lines[2].pieces == [.shown("--- a/made-up.py")])
    #expect(lines[6].pieces == [.shown("    return 1")])
    #expect(lines[7].pieces == [.shown("    return 2")])
}

@Test func questionsChangeLinesKeepAnUnseenCharacterSpelledOutOnItsLine() {
    // A change with no file head, its second line hiding a zero width space.
    let text = "+a\n+b\u{200B}c\n-d"
    let lines = questionsChangeLines(
        MarkedText(
            text: text, source: .model,
            unseen: [Unseen(start: 5, end: 6, name: "ZERO WIDTH SPACE")], cut: false))
    #expect(lines.map(\.kind) == [.added, .added, .removed])
    #expect(lines[1].pieces == [.shown("b"), .unseen("ZERO WIDTH SPACE"), .shown("c")])
    #expect(
        questionsChangeLineCount(MarkedText(text: text, source: .model, unseen: [], cut: true)) == 3
    )
}

@Test func questionsPushWordsSayAFilesChangeAsTheCanvasDoes() {
    #expect(QuestionsPushWords.lineCounts(added: 12, removed: 3) == "+12  -3")
    #expect(QuestionsPushWords.lineCounts(added: 4, removed: 0) == "+4")
    #expect(QuestionsPushWords.lineCounts(added: 0, removed: 2) == "-2")
    #expect(
        QuestionsPushWords.startShown(lines: 40) == "The start of the change: its first 40 lines.")
    #expect(QuestionsPushWords.status("modified") == nil)
    #expect(QuestionsPushWords.status("added") == .words("new"))
    #expect(QuestionsPushWords.status("made_up") == .notKnown(RecordText("made_up", look: .mono)))
}
