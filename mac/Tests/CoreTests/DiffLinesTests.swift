// A change's lines, told apart as `git diff` writes them.

import Core
import LinkRecords
import Testing

@Test func aChangesLinesAreToldApartAsGitDiffWritesThem() {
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
    let lines = diffLines(
        of: MarkedText(text: diff, source: .model, unseen: [], cut: false))
    #expect(
        lines.map(\.kind) == [.head, .head, .head, .head, .head, .kept, .removed, .added, .head])
    #expect(lines[2].pieces == [.shown("--- a/made-up.py")])
    #expect(lines[6].pieces == [.shown("    return 1")])
    #expect(lines[7].pieces == [.shown("    return 2")])
}

@Test func aChangesLinesKeepAnUnseenCharacterSpelledOutOnItsLine() {
    // A change with no file head, its second line hiding a zero width space.
    let text = "+a\n+b\u{200B}c\n-d"
    let lines = diffLines(
        of: MarkedText(
            text: text, source: .model,
            unseen: [Unseen(start: 5, end: 6, name: "ZERO WIDTH SPACE")], cut: false))
    #expect(lines.map(\.kind) == [.added, .added, .removed])
    #expect(lines[1].pieces == [.shown("b"), .unseen("ZERO WIDTH SPACE"), .shown("c")])
    #expect(
        diffLineCount(of: MarkedText(text: text, source: .model, unseen: [], cut: true)) == 3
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
